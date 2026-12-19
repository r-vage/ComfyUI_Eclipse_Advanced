# Routes for video, audio, timeline images and character shot planning.

import asyncio
import os
import re
import secrets
import sys
import threading
from functools import lru_cache
from io import BytesIO

# Prevent shadowing of ComfyUI's top-level utils package by comfy/utils.py when nodes.py has been imported first.
if "utils" not in sys.modules:
    try:
        import utils  # type: ignore  # noqa: F401
    except ImportError:
        pass

import folder_paths  # type: ignore
from aiohttp import web  # type: ignore
from PIL import Image, ImageOps, UnidentifiedImageError  # type: ignore
from server import PromptServer  # type: ignore

from .logger import log
from .media_upload import (
    VIDEO_EXTENSIONS,
    media_subfolder,
    save_input_media,
    valid_upload_name,
)
from .network_security import read_stream_limited
from .request_security import (
    global_mutation_denial,
    read_json_object_request,
)

_MAX_IMAGE_BYTES = 100 * 1024 * 1024
_LOAD_IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".gif",
    ".tiff",
    ".tif",
}
_LOAD_IMAGE_THUMBNAIL_SIZE = (192, 192)
_LOAD_IMAGE_THUMBNAIL_QUALITY = 80
_AUDIO_SLICE_SEMAPHORE = asyncio.Semaphore(2)


def _resolve_load_image_path(filename: str, subfolder: str, source_type: str) -> str:
    # Resolve the same input/output tuple used by ComfyUI's /view endpoint while
    # keeping every thumbnail read inside its selected base directory.
    if source_type not in {"input", "output"}:
        raise ValueError("Invalid image type")
    if (
        not filename
        or filename in {".", ".."}
        or "\x00" in filename
        or "/" in filename
        or "\\" in filename
    ):
        raise ValueError("Invalid filename")
    if os.path.splitext(filename)[1].lower() not in _LOAD_IMAGE_EXTENSIONS:
        raise ValueError("Unsupported image format")

    normalized_subfolder = subfolder
    if "\x00" in normalized_subfolder or "\\" in normalized_subfolder:
        raise ValueError("Invalid subfolder")
    parts = normalized_subfolder.split("/") if normalized_subfolder else []
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("Invalid subfolder")

    base_dir = (
        folder_paths.get_input_directory()
        if source_type == "input"
        else folder_paths.get_output_directory()
    )
    real_base = os.path.realpath(base_dir)
    real_path = os.path.realpath(os.path.join(real_base, *parts, filename))
    try:
        if os.path.commonpath((real_base, real_path)) != real_base:
            raise ValueError("Invalid image path")
    except ValueError as error:
        raise ValueError("Invalid image path") from error
    return real_path


def _render_load_image_thumbnail(image_path: str) -> bytes:
    # Decode and resize in a worker thread. copy() fixes the selected initial
    # frame before the source container is closed, including animated formats.
    with Image.open(image_path) as source_image:
        source_image.seek(0)
        frame = ImageOps.exif_transpose(source_image.copy())
        frame.thumbnail(_LOAD_IMAGE_THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
        if "A" in frame.getbands() or "transparency" in frame.info:
            frame = frame.convert("RGBA")
        else:
            frame = frame.convert("RGB")
        output = BytesIO()
        frame.save(
            output,
            format="WEBP",
            quality=_LOAD_IMAGE_THUMBNAIL_QUALITY,
            save_all=False,
        )
        return output.getvalue()


class AppearanceEndpoints:
    def __init__(self):
        from .config_store import get_config_snapshot, update_config_values
        from .node_designs import (
            available_node_design,
            load_node_designs,
            valid_design_id,
        )

        routes = PromptServer.instance.routes

        @routes.get("/eclipse-advanced/themes")
        async def themes(_request):
            return web.json_response(await asyncio.to_thread(load_node_designs), headers={"Cache-Control": "no-store"})

        @routes.get("/eclipse-advanced/config/all")
        async def get_appearance(_request):
            config = get_config_snapshot()
            design = config.get("node_design")
            return web.json_response({
                "node_design": design if valid_design_id(design) else "neutral",
                "theme_manual_colors": config.get("theme_manual_colors") is True,
                "use_sliders": config.get("use_sliders") is True,
            }, headers={"Cache-Control": "no-store"})

        @routes.post("/eclipse-advanced/config/update")
        async def update_appearance(request):
            denied = global_mutation_denial(request)
            if denied is not None:
                return denied
            data = await read_json_object_request(request)
            if not data or data.keys() - {"node_design", "theme_manual_colors", "use_sliders"}:
                return web.json_response({"success": False, "error": "Unknown appearance setting"}, status=400)
            if "theme_manual_colors" in data and not isinstance(data["theme_manual_colors"], bool):
                return web.json_response({"success": False, "error": "Manual recoloring must be boolean"}, status=400)
            if "use_sliders" in data and not isinstance(data["use_sliders"], bool):
                return web.json_response({"success": False, "error": "Use sliders must be boolean"}, status=400)
            if "node_design" in data and not await asyncio.to_thread(available_node_design, data["node_design"]):
                return web.json_response({"success": False, "error": "Select an available node design"}, status=400)
            if not await asyncio.to_thread(update_config_values, data):
                return web.json_response({"success": False, "error": "Could not save appearance settings"}, status=500)
            return web.json_response({"success": True, "updated": data})


class VideoGuidanceEndpoints:
    # Read, preview and save the H3 source-guidance template.

    def __init__(self):
        from . import h3_guidance_template
        from .json_store import JsonStoreError
        from .request_security import same_origin_browser_request

        async def respond(operation, *args):
            try:
                result = await asyncio.to_thread(operation, *args)
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except h3_guidance_template.TemplateConflict as error:
                return web.json_response({"error": str(error)}, status=409)
            except FileNotFoundError as error:
                return web.json_response({"error": str(error)}, status=404)
            except (TypeError, ValueError) as error:
                return web.json_response({"error": str(error)}, status=400)
            except (OSError, JsonStoreError):
                return web.json_response({"error": "Could not access the video guidance template."}, status=500)

        @PromptServer.instance.routes.get("/eclipse-advanced/video/source-guidance/template")
        async def h3_prompt_template(_request):
            return await respond(h3_guidance_template.editor_document)

        @PromptServer.instance.routes.post("/eclipse-advanced/video/source-guidance/template/preview")
        async def preview_h3_prompt_template(request):
            from .minimax_h3_prompts import preview_reference_prompt

            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin preview request rejected."}, status=403)
            data = await read_json_object_request(request, max_bytes=96 * 1024)
            if set(data) != {"template", "guide", "pictured", "audio", "shot_text"}:
                return web.json_response({"error": "Expected a draft template and its preview inputs."}, status=400)
            return await respond(preview_reference_prompt, data["template"], data["guide"],
                                 data["pictured"], data["audio"], data["shot_text"])

        @PromptServer.instance.routes.post("/eclipse-advanced/video/source-guidance/template")
        async def save_h3_prompt_template(request):
            denied = global_mutation_denial(request)
            if denied is not None:
                return denied
            data = await read_json_object_request(request)
            if set(data) != {"template", "revision"}:
                return web.json_response({"error": "Expected the H3 prompt template and its revision."}, status=400)
            return await respond(h3_guidance_template.save_template, data["template"], data["revision"])


class LoadImageEndpoints:
    # Image browser listing, thumbnails, upload and deletion.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):

        @PromptServer.instance.routes.get("/eclipse-advanced/load_image/metadata")
        async def image_metadata_endpoint(request):
            from .image_metadata import read_generation_metadata

            try:
                image_path = _resolve_load_image_path(
                    request.query.get("filename", ""), request.query.get("subfolder", ""),
                    request.query.get("type", ""),
                )
                values = await asyncio.to_thread(read_generation_metadata, image_path)
            except FileNotFoundError:
                return web.json_response({"error": "Image not found"}, status=404)
            except (OSError, UnidentifiedImageError, ValueError, TypeError, RecursionError):
                return web.json_response({"error": "Image metadata could not be read"}, status=400)
            return web.json_response({"values": values}, headers={"Cache-Control": "no-store"})

        @PromptServer.instance.routes.get("/eclipse-advanced/load_image/list")
        async def list_input_images_endpoint(request):
            # GET /eclipse-advanced/load_image/list
            #
            # Returns an up-to-date list of images in the ComfyUI input folder
            # (including subfolders), sorted alphabetically.
            _img_exts = {
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".bmp",
                ".gif",
                ".tiff",
                ".tif",
            }
            try:
                input_dir = folder_paths.get_input_directory()
                results = []
                for root, _dirs, filenames in os.walk(input_dir):
                    for f in filenames:
                        if os.path.splitext(f)[1].lower() not in _img_exts:
                            continue
                        full = os.path.join(root, f)
                        if not os.path.isfile(full):
                            continue
                        rel = os.path.relpath(full, input_dir).replace("\\", "/")
                        results.append(rel)
                files = sorted(results)
                return web.json_response({"success": True, "files": files})
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("LoadImage", f"Error listing images: {e}")
                return web.json_response(
                    {"success": False, "error": str(e)}, status=500
                )

        @PromptServer.instance.routes.get("/eclipse-advanced/load_image/list_output")
        async def list_output_images_endpoint(request):
            # GET /eclipse-advanced/load_image/list_output
            #
            # Returns image files in the ComfyUI output folder (including subfolders),
            # sorted by modification time descending (newest first).
            _img_exts = {
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".bmp",
                ".gif",
                ".tiff",
                ".tif",
            }
            try:
                output_dir = folder_paths.get_output_directory()
                results = []
                for root, _dirs, filenames in os.walk(output_dir):
                    for f in filenames:
                        if os.path.splitext(f)[1].lower() not in _img_exts:
                            continue
                        full = os.path.join(root, f)
                        if not os.path.isfile(full):
                            continue
                        rel = os.path.relpath(full, output_dir).replace("\\", "/")
                        try:
                            mtime = os.path.getmtime(full)
                        except Exception:  # noqa: BLE001 - cache cleanup is best effort
                            mtime = 0
                        results.append((rel, mtime))
                results.sort(key=lambda x: x[1], reverse=True)
                files = [r[0] for r in results]
                return web.json_response({"success": True, "files": files})
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("LoadImage", f"Error listing output images: {e}")
                return web.json_response(
                    {"success": False, "error": str(e)}, status=500
                )

        @PromptServer.instance.routes.get("/eclipse-advanced/load_image/thumbnail")
        async def load_image_thumbnail_endpoint(request):
            # GET /eclipse-advanced/load_image/thumbnail
            #
            # Returns a static, bounded picker thumbnail for an input/output image.
            # Animated sources deliberately contribute only their initial frame.
            filename = request.query.get("filename", "")
            subfolder = request.query.get("subfolder", "")
            source_type = request.query.get("type", "").strip()
            try:
                image_path = _resolve_load_image_path(
                    filename,
                    subfolder,
                    source_type,
                )
            except ValueError as error:
                return web.json_response({"error": str(error)}, status=400)

            if not os.path.isfile(image_path):
                return web.json_response({"error": "Image not found"}, status=404)

            try:
                thumbnail = await asyncio.to_thread(
                    _render_load_image_thumbnail,
                    image_path,
                )
            except FileNotFoundError:
                return web.json_response({"error": "Image not found"}, status=404)
            except (OSError, UnidentifiedImageError, ValueError):
                return web.json_response(
                    {"error": "Image could not be decoded"},
                    status=422,
                )
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "LoadImage",
                    f"Thumbnail generation failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"error": "Thumbnail generation failed"},
                    status=500,
                )

            return web.Response(
                body=thumbnail,
                content_type="image/webp",
                headers={"Cache-Control": "no-store"},
            )

        log.debug("LoadImage", "Registered Load Image endpoints")

        @PromptServer.instance.routes.post("/eclipse-advanced/load_image/upload")
        async def upload_images_endpoint(request):
            # Keep one selection per uploaded part, including repeated timeline slots.
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            saved = []
            reused = 0
            errors = []
            try:
                reader = await request.multipart()
                input_dir = folder_paths.get_input_directory()

                async for part in reader:
                    if part.name != "images":
                        await read_stream_limited(
                            part, _MAX_IMAGE_BYTES, collect=False
                        )
                        continue

                    safe_name = part.filename or ""
                    if not valid_upload_name(safe_name):
                        errors.append(f"Invalid filename: {safe_name}")
                        await read_stream_limited(
                            part, _MAX_IMAGE_BYTES, collect=False
                        )
                        continue

                    ext = os.path.splitext(safe_name)[1].lower()
                    if ext not in _LOAD_IMAGE_EXTENSIONS:
                        errors.append(f"Unsupported format: {safe_name}")
                        await read_stream_limited(
                            part, _MAX_IMAGE_BYTES, collect=False
                        )
                        continue

                    # Read file data in bounded chunks. Do not trust multipart
                    # headers to enforce the per-file limit.
                    data = await read_stream_limited(part, _MAX_IMAGE_BYTES)
                    if not data:
                        errors.append(f"Empty file: {safe_name}")
                        continue

                    final_name, existing = await asyncio.to_thread(
                        save_input_media, input_dir, safe_name, BytesIO(data)
                    )

                    saved.append(final_name)
                    reused += existing
                    action = "Reused" if existing else "Uploaded"
                    log.msg("LoadImage", f"{action} '{final_name}' in input folder")

                return web.json_response(
                    {"success": True, "files": saved, "errors": errors, "reused": reused}
                )
            except ValueError as e:
                log.warning("LoadImage", f"Rejected oversized upload: {e}")
                return web.json_response(
                    {
                        "success": False,
                        "error": "File too large (max 100MB per image)",
                        "files": saved,
                    },
                    status=413,
                )
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("LoadImage", f"Error uploading images: {e}")
                return web.json_response(
                    {"success": False, "error": str(e), "files": saved}, status=500
                )


class ShotPlannerEndpoints:
    # Editable pool reload and explicit project reservation reset.

    def __init__(self):
        from .shot_planner_pools import ensure_pool_files

        try:
            ensure_pool_files()
        except (OSError, ValueError):
            log.warning("ShotPlanner", "Could not initialize planner files; use Reload planner files for details.")

        @PromptServer.instance.routes.get("/eclipse-advanced/shot_planner/pools")
        async def reload_pools(_request):
            from .shot_planner_pools import pool_summary

            try:
                result = await asyncio.to_thread(pool_summary)
            except ValueError as error:
                return web.json_response({"success": False, "error": str(error)}, status=400,
                                         headers={"Cache-Control": "no-store"})
            return web.json_response(result, headers={"Cache-Control": "no-store"})

        @PromptServer.instance.routes.post("/eclipse-advanced/shot_planner/reset")
        async def reset_planner(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            from .json_store import JsonStoreError
            from .shot_planner import reset_reservations

            data = await read_json_object_request(request, max_bytes=4096)
            if data.get("confirmation") != "reset":
                return web.json_response({"success": False, "error": "Reset confirmation is required."}, status=400)
            try:
                result = await asyncio.to_thread(reset_reservations, folder_paths.get_output_directory(), data.get("project"))
            except ValueError as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except (OSError, JsonStoreError):
                return web.json_response({"success": False, "error": "Could not reset the ledger. Check its file permissions and JSON; no history was replaced."}, status=409)
            return web.json_response(result, headers={"Cache-Control": "no-store"})


async def _upload_media(request, kind):
    denial = global_mutation_denial(request)
    if denial is not None:
        return denial
    try:
        # aiohttp spools large files and enforces the configured server limit.
        field = (await request.post()).get(kind)
        if not isinstance(field, web.FileField) or not valid_upload_name(field.filename):
            return web.json_response({"error": f"Invalid {kind} filename"}, status=400)
        if kind == "video" and os.path.splitext(field.filename)[1].lower() not in VIDEO_EXTENSIONS:
            return web.json_response({"error": "Unsupported video format"}, status=400)
        if kind == "audio" and not media_subfolder(field.filename):
            return web.json_response({"error": "Unsupported audio or video format"}, status=400)
        root = folder_paths.get_input_directory()
        path, reused = await asyncio.to_thread(save_input_media, root, field.filename, field.file)
    except web.HTTPRequestEntityTooLarge:
        return web.json_response({"error": "File exceeds the server upload limit"}, status=413)
    except ValueError:
        return web.json_response({"error": f"Invalid or empty {kind} upload"}, status=400)
    except OSError as error:
        log.error("MediaUpload", f"Could not save uploaded {kind}: {error}")
        return web.json_response({"error": f"Could not save uploaded {kind}"}, status=500)

    subfolder, _, name = path.rpartition("/")
    manager = getattr(PromptServer.instance, "asset_manager", None)
    if manager is not None:
        await asyncio.to_thread(
            manager.register_upload, abs_path=os.path.join(root, *path.split("/")), name=name,
            upload_type="input", subfolder=subfolder, content_written=not reused,
        )
    return web.json_response({"type": "input", "subfolder": subfolder, "name": name, "reused": reused})


class LoadVideoEndpoints:
    # File browsing/probes are read-only. Explicit previews own bounded temporary
    # artifacts and cancellation events, never a persistent server-side playlist.
    def __init__(self):
        from .request_security import same_origin_browser_request
        from .video_helpers import preview_video_file
        from .video_loader import (
            file_version,
            load_playlist,
            probe_video,
            resolve_video_file,
            video_thumbnail,
        )
        from .video_timing import media_cancellation, media_progress_callback

        routes = PromptServer.instance.routes
        workers = asyncio.Semaphore(2)
        jobs = {}
        running = set()

        @lru_cache(maxsize=64)
        def thumbnail(path, version):
            return video_thumbnail(path)

        @lru_cache(maxsize=64)
        def probe(path, version):
            return probe_video(path, allow_alpha=True)

        def reference(request):
            return {name: request.query.get(name, default) for name, default in
                    (("type", "input"), ("subfolder", ""), ("filename", ""))}

        def discard(identity):
            job = jobs.pop(identity, None)
            if job:
                job["cancel"].set()
                job.pop("video", None)
                job["expiry"].cancel()

        @routes.post("/eclipse-advanced/load_video/upload")
        async def video_upload(request):
            return await _upload_media(request, "video")

        @routes.get("/eclipse-advanced/load_video/list")
        async def video_list(request):
            source = request.query.get("type", "input")
            if source not in ("input", "output"):
                return web.json_response({"error": "Invalid video folder"}, status=400)

            def list_files():
                root = folder_paths.get_input_directory() if source == "input" else folder_paths.get_output_directory()
                result = []
                for directory, _subdirs, filenames in os.walk(root, followlinks=False):
                    for filename in filenames:
                        if os.path.splitext(filename)[1].lower() not in VIDEO_EXTENSIONS:
                            continue
                        subfolder = os.path.relpath(directory, root).replace(os.sep, "/")
                        ref = {"type": source, "subfolder": "" if subfolder == "." else subfolder, "filename": filename}
                        try:
                            path = resolve_video_file(ref)
                            version, size = file_version(path)
                        except (ValueError, OSError):
                            continue
                        result.append({**ref, "modified": version // 1000000, "size": size})
                        if len(result) >= 10000:
                            return result, True
                return result, False

            async with workers:
                files, truncated = await asyncio.to_thread(list_files)
            files.sort(key=lambda item: (item["subfolder"], item["filename"].casefold()))
            return web.json_response({"files": files, "truncated": truncated})

        @routes.get("/eclipse-advanced/load_video/probe")
        async def video_probe(request):
            try:
                ref = reference(request)
                path = resolve_video_file(ref)
                version = file_version(path)
                async with workers:
                    result = await asyncio.to_thread(probe, path, version)
                # ComfyUI's /view endpoint needs the actual location of a moved input.
                if ref["type"] == "input" and not ref["subfolder"]:
                    root = os.path.realpath(folder_paths.get_input_directory())
                    if os.path.dirname(path) == os.path.join(root, "videos"):
                        result = {**result, "input_subfolder": "videos"}
                return web.json_response(result)
            except (ValueError, OSError) as error:
                return web.json_response({"error": str(error)}, status=422)
            except Exception as error:  # noqa: BLE001 - media boundary
                return web.json_response({"error": f"Cannot probe video ({type(error).__name__})"}, status=422)

        @routes.get("/eclipse-advanced/load_video/thumbnail")
        async def video_poster(request):
            try:
                path = resolve_video_file(reference(request))
                version = file_version(path)
                etag = f'"{version[0]}-{version[1]}"'
                if request.headers.get("If-None-Match") == etag:
                    return web.Response(status=304, headers={"ETag": etag})
                async with workers:
                    data = await asyncio.to_thread(thumbnail, path, version)
                return web.Response(body=data, content_type="image/webp", headers={"ETag": etag, "Cache-Control": "private, max-age=0, must-revalidate"})
            except Exception as error:  # noqa: BLE001 - media boundary
                return web.json_response({"error": f"Poster unavailable ({type(error).__name__})"}, status=422)

        async def render(identity, payload):
            job = jobs.get(identity)
            if job is None:
                return

            def process():
                token = media_cancellation.set(job["cancel"])
                progress_token = media_progress_callback.set(lambda progress: job.update(progress=progress))
                try:
                    return load_playlist(payload["playlist"],
                                         **{name: payload[name] for name in ("width", "height", "fit", "timing_mode", "fps",
                                                                           "blend_mode", "blend_duration", "style", "style_strength", "style_period") if name in payload})[0]
                finally:
                    media_progress_callback.reset(progress_token)
                    media_cancellation.reset(token)

            try:
                async with workers:
                    if job["cancel"].is_set():
                        return
                    video = await asyncio.to_thread(process)
                if identity in jobs and not job["cancel"].is_set():
                    job.update(video=video, result=preview_video_file(video)[1], status="complete")
            except Exception as error:  # noqa: BLE001 - job boundary
                job.update(status="error", error=str(error))
            finally:
                job.pop("task", None)

        @routes.post("/eclipse-advanced/load_video/preview")
        async def create_video_preview(request):
            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin preview request rejected"}, status=403)
            payload = await read_json_object_request(request, max_bytes=262144)
            if not isinstance(payload.get("playlist"), str):
                return web.json_response({"error": "playlist is required"}, status=400)
            if len(jobs) >= 8:
                return web.json_response({"error": "Preview limit reached; cancel or close an existing preview"}, status=429)
            identity = secrets.token_urlsafe(24)
            jobs[identity] = {"status": "running", "cancel": threading.Event(),
                              "expiry": asyncio.get_running_loop().call_later(1800, discard, identity)}
            task = asyncio.create_task(render(identity, payload))
            jobs[identity]["task"] = task
            running.add(task)
            task.add_done_callback(running.discard)
            return web.json_response({"id": identity, "status": "running"})

        @routes.get("/eclipse-advanced/load_video/preview/{identity}")
        async def get_video_preview(request):
            job = jobs.get(request.match_info["identity"])
            if job is None:
                return web.json_response({"error": "Preview expired"}, status=404)
            return web.json_response({key: job[key] for key in ("status", "result", "error", "progress") if key in job},
                                     headers={"Cache-Control": "no-store"})

        @routes.delete("/eclipse-advanced/load_video/preview/{identity}")
        async def cancel_video_preview(request):
            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin preview request rejected"}, status=403)
            discard(request.match_info["identity"])
            return web.json_response({"success": True})

        async def cleanup(_app):
            for identity in list(jobs):
                discard(identity)
            if running:
                await asyncio.gather(*list(running), return_exceptions=True)

        server_app = getattr(PromptServer.instance, "app", None)
        if server_app is not None:
            server_app.on_cleanup.append(cleanup)


class PromptReviewEndpoints:
    def __init__(self):
        from .prompt_review import MAX_REQUEST_BYTES, broker
        from .request_security import same_origin_browser_request

        async def payload_for(request, max_bytes):
            if not same_origin_browser_request(request):
                raise web.HTTPForbidden(text="Cross-origin prompt review request rejected")
            payload = await read_json_object_request(request, max_bytes=max_bytes)
            client = payload.get("client_id")
            if not isinstance(client, str) or not 1 <= len(client) <= 256:
                raise web.HTTPBadRequest(text="A ComfyUI client_id is required")
            return payload

        @PromptServer.instance.routes.post("/eclipse-advanced/prompt-review/pending")
        async def pending_reviews(request):
            payload = await payload_for(request, 4096)
            workflow = payload.get("workflow_id")
            if workflow is not None and (not isinstance(workflow, str) or len(workflow) > 256):
                return web.json_response({"error": "Invalid workflow_id"}, status=400)
            return web.json_response({"reviews": broker.pending(payload["client_id"], workflow)},
                                     headers={"Cache-Control": "no-store"})

        @PromptServer.instance.routes.post("/eclipse-advanced/prompt-review/respond")
        async def respond_review(request):
            payload = await payload_for(request, MAX_REQUEST_BYTES)
            token, prompt_id = payload.get("token"), payload.get("prompt_id")
            if (not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{32}", token)
                    or not isinstance(prompt_id, str) or not 1 <= len(prompt_id) <= 256):
                return web.json_response({"error": "A current review token and prompt_id are required"}, status=400)
            try:
                accepted = broker.decide(token=token, prompt_id=prompt_id, client_id=payload["client_id"],
                                         action=payload.get("action"), texts=payload.get("texts"))
            except (ValueError, TypeError, UnicodeError) as error:
                return web.json_response({"error": str(error)}, status=400)
            if not accepted:
                return web.json_response({"error": "This review is no longer waiting. Refresh its status."}, status=409)
            return web.json_response({"success": True})


class VideoRunPromptEndpoints:
    def __init__(self):
        @PromptServer.instance.routes.post("/eclipse-advanced/video_run/report")
        async def preview_report(request):
            import asyncio

            from .json_store import JsonStoreError
            from .request_security import same_origin_browser_request
            from .video_run_history import selected_run_path
            from .video_run_report import preview_run_report

            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin report request rejected"}, status=403)
            payload = await read_json_object_request(request, max_bytes=8192)
            try:
                path = selected_run_path(payload.get("saved_run"), payload.get("backup"))
                report = await asyncio.to_thread(preview_run_report, path)
                return web.json_response({"report": report}, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError, KeyError, TypeError, JsonStoreError):
                return web.json_response({"error": "Could not read the selected saved run report."}, status=400)

        @PromptServer.instance.routes.post("/eclipse-advanced/video_run/prompts")
        async def read_part_prompts(request):
            import asyncio

            from .request_security import same_origin_browser_request
            from .video_part_prompts import prompt_catalog
            from .video_run_history import selected_run_path

            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin prompt request rejected"}, status=403)
            payload = await read_json_object_request(request, max_bytes=8192)
            selected = payload.get("saved_run")
            if not isinstance(selected, str) or not selected or len(selected) > 4096:
                return web.json_response({"error": "Select a saved run first."}, status=400)
            try:
                path = selected_run_path(selected, payload.get("backup"))
                result = await asyncio.to_thread(prompt_catalog, path)
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError, KeyError, TypeError) as error:
                return web.json_response({"error": str(error)}, status=400)

        @PromptServer.instance.routes.post("/eclipse-advanced/video_run/backups")
        async def read_backups(request):
            import asyncio

            from .request_security import same_origin_browser_request
            from .video_run_history import backup_catalog

            if not same_origin_browser_request(request):
                return web.json_response({"error": "Cross-origin backup request rejected"}, status=403)
            payload = await read_json_object_request(request, max_bytes=8192)
            try:
                result = await asyncio.to_thread(backup_catalog, payload.get("saved_run"))
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError, KeyError, TypeError) as error:
                return web.json_response({"error": str(error)}, status=400)

        @PromptServer.instance.routes.post("/eclipse-advanced/video_run/restore")
        async def restore_run_backup(request):
            import asyncio

            from .video_run_history import restore_backup

            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            payload = await read_json_object_request(request, max_bytes=8192)
            try:
                result = await asyncio.to_thread(restore_backup, payload.get("saved_run"),
                                                payload.get("backup"), payload.get("revision"))
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except (OSError, ValueError, KeyError, TypeError) as error:
                return web.json_response({"error": str(error)}, status=400)


class LoopEndpoints:
    def __init__(self):
        @PromptServer.instance.routes.post("/eclipse-advanced/loop/stop")
        async def stop_loop(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            payload = await read_json_object_request(request, max_bytes=1024)
            token, prompt_id = payload.get("token"), payload.get("prompt_id")
            if (not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{32}", token)
                    or not isinstance(prompt_id, str) or not 1 <= len(prompt_id) <= 256):
                return web.json_response({"error": "A current loop token and prompt_id are required."}, status=400)
            from .loop import request_stop

            if not request_stop(token, prompt_id):
                return web.json_response({"error": "This loop is no longer running."}, status=409)
            return web.json_response({"success": True})


class SystemAudioRecorderEndpoints:
    # Secure lifecycle endpoints for the process-wide system-output recorder.

    def __init__(self):
        from .system_audio import SystemAudioError, system_audio_recorder

        self._error_type = SystemAudioError
        self._recorder = system_audio_recorder
        self._register_endpoints()

    @staticmethod
    def _error_response(error) -> web.Response:
        return web.json_response(
            {"success": False, "error": str(error)}, status=error.status
        )

    def _required(self, data, *names):
        missing = [name for name in names if name not in data]
        if missing:
            raise self._error_type(
                f"Missing required recorder field(s): {', '.join(missing)}."
            )

    def _register_endpoints(self):
        @PromptServer.instance.routes.get("/eclipse-advanced/system_audio/devices")
        async def get_devices(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                result = await asyncio.to_thread(self._recorder.list_devices)
                return web.json_response({"success": True, **result})
            except self._error_type as error:
                return self._error_response(error)
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "SystemAudioRecorder",
                    f"Device enumeration failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"success": False, "error": "Could not enumerate audio devices."},
                    status=500,
                )

        @PromptServer.instance.routes.post("/eclipse-advanced/system_audio/start")
        async def start_recording(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await read_json_object_request(request, max_bytes=4096)
                self._required(
                    data,
                    "node_id",
                    "filename_prefix",
                    "format",
                    "mp3_bitrate",
                    "output_device",
                    "strip_start_silence",
                    "silence_threshold_db",
                )
                result = await asyncio.to_thread(
                    self._recorder.start,
                    node_id=data["node_id"],
                    filename_prefix=data["filename_prefix"],
                    output_format=data["format"],
                    bitrate=data["mp3_bitrate"],
                    device_id=data["output_device"],
                    strip_start_silence=data["strip_start_silence"],
                    silence_threshold_db=data["silence_threshold_db"],
                )
                return web.json_response(result)
            except web.HTTPException:
                raise
            except self._error_type as error:
                return self._error_response(error)
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "SystemAudioRecorder",
                    f"Start failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"success": False, "error": "Could not start system audio capture."},
                    status=500,
                )

        async def _token_operation(request, operation):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await read_json_object_request(request, max_bytes=4096)
                self._required(data, "node_id", "token")
                result = await asyncio.to_thread(
                    operation,
                    node_id=data["node_id"],
                    token=data["token"],
                )
                return web.json_response(result)
            except web.HTTPException:
                raise
            except self._error_type as error:
                return self._error_response(error)
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "SystemAudioRecorder",
                    f"Lifecycle operation failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"success": False, "error": "Recorder operation failed."},
                    status=500,
                )

        async def _processing_operation(request, operation):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await read_json_object_request(request, max_bytes=4096)
                self._required(
                    data,
                    "node_id",
                    "token",
                    "filename_prefix",
                    "format",
                    "mp3_bitrate",
                    "strip_start_silence",
                    "silence_threshold_db",
                )
                result = await asyncio.to_thread(
                    operation,
                    node_id=data["node_id"],
                    token=data["token"],
                    filename_prefix=data["filename_prefix"],
                    output_format=data["format"],
                    bitrate=data["mp3_bitrate"],
                    strip_start_silence=data["strip_start_silence"],
                    silence_threshold_db=data["silence_threshold_db"],
                )
                return web.json_response(result)
            except web.HTTPException:
                raise
            except self._error_type as error:
                return self._error_response(error)
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "SystemAudioRecorder",
                    f"Processing operation failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"success": False, "error": "Recorder processing failed."},
                    status=500,
                )

        @PromptServer.instance.routes.post("/eclipse-advanced/system_audio/stop")
        async def stop_recording(request):
            return await _processing_operation(request, self._recorder.stop)

        @PromptServer.instance.routes.post("/eclipse-advanced/system_audio/reprocess")
        async def reprocess_recording(request):
            return await _processing_operation(request, self._recorder.reprocess)

        @PromptServer.instance.routes.post("/eclipse-advanced/system_audio/abort")
        async def abort_recording(request):
            return await _token_operation(request, self._recorder.abort)

        @PromptServer.instance.routes.post("/eclipse-advanced/system_audio/status")
        async def recording_status(request):
            return await _token_operation(request, self._recorder.status)

        @PromptServer.instance.routes.post("/eclipse-advanced/system_audio/release")
        async def release_recording(request):
            return await _token_operation(request, self._recorder.release)


class AudioSliceEndpoints:
    # REST endpoints for serving sliced audio segments.
    #
    # GET /eclipse-advanced/audio_slice
    #   Query: filename=str, start_time=float, duration=float
    #   → Returns the dynamically sliced audio file in WAV format.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):
        @PromptServer.instance.routes.post("/eclipse-advanced/audio/upload")
        async def audio_upload(request):
            return await _upload_media(request, "audio")

        @PromptServer.instance.routes.get("/eclipse-advanced/audio/files")
        async def get_audio_files(request):
            from .audio_loading import audio_files

            return web.json_response({"files": await asyncio.to_thread(audio_files)})

        @PromptServer.instance.routes.get("/eclipse-advanced/audio_slice")
        async def get_audio_slice(request):
            try:
                params = request.query
                filename = params.get("filename", "")
                if not filename:
                    return web.Response(text="filename parameter required", status=400)

                try:
                    from .audio_loading import audio_file_path

                    audio_path = audio_file_path(filename)
                except Exception as e:  # noqa: BLE001 - per-slice isolation
                    return web.Response(text=f"Invalid file path: {e}", status=400)

                if not os.path.isfile(audio_path):
                    return web.Response(text=f"File not found: {filename}", status=404)

                try:
                    start_time = float(params.get("start_time", 0.0))
                    duration = float(params.get("duration", 0.0))
                except ValueError:
                    return web.Response(
                        text="Invalid start_time or duration parameter", status=400
                    )

                from .audio import load_audio_file

                def _decode_and_encode_audio() -> bytes:
                    import io as python_io
                    import wave

                    import torch  # type: ignore

                    waveform, sample_rate = load_audio_file(
                        audio_path,
                        start_time=start_time,
                        duration=duration,
                    )

                    # waveform shape: [channels, samples], [samples], or
                    # [1, channels, samples]
                    if waveform.ndim == 3:
                        waveform = waveform[0]

                    waveform = torch.clamp(waveform, -1.0, 1.0)
                    int_waveform = (waveform * 32767.0).to(torch.int16)

                    if int_waveform.ndim == 2:
                        int_waveform = int_waveform.t()
                        num_channels = int_waveform.shape[1]
                    else:
                        num_channels = 1

                    pcm_data = int_waveform.cpu().numpy().tobytes()
                    buf = python_io.BytesIO()
                    with wave.open(buf, "wb") as wav_file:
                        wav_file.setnchannels(num_channels)
                        wav_file.setsampwidth(2)
                        wav_file.setframerate(sample_rate)
                        wav_file.writeframes(pcm_data)
                    return buf.getvalue()

                async with _AUDIO_SLICE_SEMAPHORE:
                    wav_bytes = await asyncio.to_thread(_decode_and_encode_audio)

                return web.Response(
                    body=wav_bytes,
                    content_type="audio/wav",
                    headers={
                        "Accept-Ranges": "bytes",
                        "Cache-Control": "no-cache",
                    },
                )
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("AudioSlice", f"Error slicing audio: {e}")
                return web.Response(text=str(e), status=500)


def initialize_endpoints():
    AppearanceEndpoints()
    VideoGuidanceEndpoints()
    LoadImageEndpoints()
    LoadVideoEndpoints()
    LoopEndpoints()
    VideoRunPromptEndpoints()
    PromptReviewEndpoints()
    ShotPlannerEndpoints()
    SystemAudioRecorderEndpoints()
    AudioSliceEndpoints()
