# ComfyUI Eclipse Advanced video, audio and character nodes.
WEB_DIRECTORY = "./js"

import sys

# Prevent shadowing of ComfyUI's top-level utils package by comfy/utils.py when nodes.py is imported first.
if "utils" not in sys.modules:
    try:
        import utils  # type: ignore  # noqa: F401 - establish the top-level module before ComfyUI imports
    except ImportError:
        pass

from .core import version
from .core.logger import log

log.msg("", f"Version: {version}")

# Initialize Eclipse folder structure
from .core.migration import run_migrations

run_migrations()

# Initialize server endpoints
try:
    from .core.server_endpoints import initialize_endpoints

    initialize_endpoints()
except Exception as e:
    log.warning("", f"Failed to initialize server endpoints: {e}")

# V3 Extension Registration
from comfy_api.latest import ComfyExtension, io  # type: ignore


class EclipseExtension(ComfyExtension):
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        # Audio and captions
        from .py.RvAudio_LoadAudio import RvAudio_LoadAudio
        from .py.RvAudio_SystemAudioRecorder import RvAudio_SystemAudioRecorder
        from .py.RvAudio_TranscribeAudio import RvAudio_TranscribeAudio
        from .py.RvAudio_LoopCalc import RvAudio_LoopCalc
        from .py.RvAudio_LoopAlignSilence import RvAudio_LoopAlignSilence
        from .py.RvPipe_IO_LyricCaptions import RvPipe_IO_LyricCaptions
        from .py.RvVideo_RenderLyricCaptionsPipe import RvVideo_RenderLyricCaptionsPipe
        from .py.RvVideo_ApplyReviewedLyricCaptions import RvVideo_ApplyReviewedLyricCaptions

        # Character references and shot planning
        from .py.RvImage_CharacterPanels import (
            RvImage_CharacterReferencePrepare,
            RvImage_CharacterReferencePack,
            RvImage_CharacterSheetPack,
            RvImage_CharacterSheetResolve,
            RvPipe_CharacterReferenceInputs,
            RvPipe_CharacterReferenceOutputs,
            RvPipe_CharacterSheetInputs,
            RvPipe_CharacterSheetOutputs,
            RvImage_CharacterSheetSplit,
        )
        from .py.RvImage_CharacterReferenceSelect import RvImage_CharacterReferenceSelect
        from .py.RvImage_Snapback import RvImage_Snapback
        from .py.RvText_CharacterShotPlanner import (
            RvPipe_CharacterShotPlannerInputs,
            RvPipe_CharacterShotPlannerOutputs,
            RvText_CharacterShotPlanner,
        )
        from .py.RvText_ShotPlanSlice import RvText_ShotPlanSlice

        # Footage, frames and video context
        from .py.RvVideo_Load import RvVideo_Load
        from .py.RvVideo_Preview import RvVideo_Preview
        from .py.RvVideo_SaveData import RvVideo_SaveData
        from .py.RvVideo_Split import RvVideo_Split
        from .py.RvVideo_TrimToShortest import RvVideo_TrimToShortest
        from .py.RvVideo_Upscale import RvVideo_Upscale
        from .py.RvVideo_FrameConsistency import RvVideo_FrameConsistency
        from .py.RvImage_BiRefNetBackgroundRemoval import RvImage_BiRefNetBackgroundRemoval

        # Timelines, conditioning and scene analysis
        from .py.RvImage_LoadImageTimeline import RvImage_LoadImageTimeline
        from .py.RvPipe_IO_ImageTimeline import RvPipe_IO_ImageTimeline
        from .py.RvVideo_ImageTimeline import RvVideo_ImageTimeline
        from .py.RvVideo_Timeline import (
            RvVideo_TimelineAudio,
            RvVideo_TimelineAudioTracks,
            RvVideo_TimelineIO,
            RvVideo_TimelineSelect,
            RvVideo_TimelineGenerationPrompts,
            RvVideo_TimelineNativeConditioning,
            RvVideo_TimelineWanStep,
        )
        from .py.RvVideo_TimelineDuration import RvVideo_TimelineDuration
        from .py.RvVideo_TimelinePipe import (
            RvVideo_TimelineInputs,
            RvVideo_TimelineOutputs,
            RvVideo_TimelinePipePlanner,
            RvVideo_TimelineResolve,
            RvVideo_TimelineSettings,
        )
        from .py.RvVideo_TimelineWriterInputs import RvVideo_TimelineWriterInputs
        from .py.RvVideo_WanLipSyncConditioning import (
            RvVideo_WanLipSyncConditioning,
            RvPipe_WanLipSyncInputs,
            RvPipe_WanLipSyncOutputs,
        )
        from .py.RvVideo_MiniMaxH3NativePlan import RvVideo_H3ImageInputs
        from .py.RvVideo_MiniMaxH3Panels import (
            RvVideo_MiniMaxH3SegmentedStepPanel,
            RvVideo_MiniMaxH3SegmentedConditioningPanel,
            RvPipe_H3AudioStepInputs,
            RvPipe_H3AudioStepOutputs,
            RvPipe_H3SegmentedConditioningInputs,
        )
        from .py.RvVideo_SceneAnalysis import (
            RvVideo_SceneDetector,
            RvVideo_SceneAnalysisPlan,
            RvVideo_SceneFrameSampler,
            RvVideo_SceneDescriptionCollector,
            RvVideo_LoadSceneAnalysis,
            RvVideo_SceneAnalysisToH3,
        )
        from .py.RvVideo_SceneTransitions import RvVideo_ApplySceneTransitions, RvVideo_TransitionToNext
        from .py.RvVideo_GuidancePreprocessor import RvVideo_GuidancePreprocessor
        from .py.RvVideo_SourceGuidance import (
            RvVideo_GuidedConditioning,
            RvVideo_GuidedDecode,
            RvVideo_SourceGuidance,
        )
        from .py.RvVideo_FrameTimeline import (
            RvVideo_TimelineLoopGate,
            RvVideo_DecodeAppendTimeline,
            RvVideo_TrimTimeline,
        )
        from .py.RvVideo_AppendClip import RvVideo_AppendClip

        # Video runs and loop control
        from .py.RvVideo_RunStorage import (
            RvVideo_RunStorage,
            RvVideo_LoadRun,
            RvVideo_RunGate,
            RvVideo_RunInfo,
        )
        from .py.RvVideo_Resume import RvVideo_LoopStart, RvVideo_PartSeed
        from .py.RvVideo_PartPromptEditor import RvVideo_PartPromptEditor
        from .py.RvVideo_LoopCalc import RvVideo_LoopCalc
        from .py.RvVideo_LoopKeepCalc import RvVideo_LoopKeepCalc
        from .py.RvImage_LoopImageSelector import RvImage_LoopImageSelector
        from .py.RvLogic_Loop import RvLogic_LoopStart, RvLogic_LoopEnd, RvLogic_LoopIteration
        from .py.RvLogic_LoopControl import RvLogic_LoopControl

        node_list = [
            # Audio and captions
            RvAudio_LoadAudio,
            RvAudio_SystemAudioRecorder,
            RvAudio_TranscribeAudio,
            RvAudio_LoopCalc,
            RvAudio_LoopAlignSilence,
            RvPipe_IO_LyricCaptions,
            RvVideo_RenderLyricCaptionsPipe,
            RvVideo_ApplyReviewedLyricCaptions,
            # Character references and shot planning
            RvImage_CharacterReferencePrepare,
            RvImage_CharacterReferencePack,
            RvImage_CharacterSheetPack,
            RvImage_CharacterSheetResolve,
            RvPipe_CharacterReferenceInputs,
            RvPipe_CharacterReferenceOutputs,
            RvPipe_CharacterSheetInputs,
            RvPipe_CharacterSheetOutputs,
            RvImage_CharacterSheetSplit,
            RvImage_CharacterReferenceSelect,
            RvImage_Snapback,
            RvPipe_CharacterShotPlannerInputs,
            RvText_CharacterShotPlanner,
            RvPipe_CharacterShotPlannerOutputs,
            RvText_ShotPlanSlice,
            # Footage, frames and video context
            RvVideo_Load,
            RvVideo_Preview,
            RvVideo_SaveData,
            RvVideo_Split,
            RvVideo_TrimToShortest,
            RvVideo_Upscale,
            RvVideo_FrameConsistency,
            RvImage_BiRefNetBackgroundRemoval,
            # Timelines, conditioning and scene analysis
            RvImage_LoadImageTimeline,
            RvPipe_IO_ImageTimeline,
            RvVideo_ImageTimeline,
            RvVideo_TimelineAudio,
            RvVideo_TimelineAudioTracks,
            RvVideo_TimelineIO,
            RvVideo_TimelineSelect,
            RvVideo_TimelineGenerationPrompts,
            RvVideo_TimelineNativeConditioning,
            RvVideo_TimelineWanStep,
            RvVideo_TimelineDuration,
            RvVideo_TimelineSettings,
            RvVideo_TimelineInputs,
            RvVideo_TimelinePipePlanner,
            RvVideo_TimelineResolve,
            RvVideo_TimelineOutputs,
            RvVideo_TimelineWriterInputs,
            RvVideo_WanLipSyncConditioning,
            RvPipe_WanLipSyncInputs,
            RvPipe_WanLipSyncOutputs,
            RvVideo_H3ImageInputs,
            RvVideo_MiniMaxH3SegmentedStepPanel,
            RvVideo_MiniMaxH3SegmentedConditioningPanel,
            RvPipe_H3AudioStepInputs,
            RvPipe_H3AudioStepOutputs,
            RvPipe_H3SegmentedConditioningInputs,
            RvVideo_SceneDetector,
            RvVideo_SceneAnalysisPlan,
            RvVideo_SceneFrameSampler,
            RvVideo_SceneDescriptionCollector,
            RvVideo_LoadSceneAnalysis,
            RvVideo_SceneAnalysisToH3,
            RvVideo_ApplySceneTransitions,
            RvVideo_TransitionToNext,
            RvVideo_GuidancePreprocessor,
            RvVideo_GuidedConditioning,
            RvVideo_GuidedDecode,
            RvVideo_SourceGuidance,
            RvVideo_TimelineLoopGate,
            RvVideo_DecodeAppendTimeline,
            RvVideo_TrimTimeline,
            RvVideo_AppendClip,
            # Video runs and loop control
            RvVideo_RunStorage,
            RvVideo_LoadRun,
            RvVideo_RunGate,
            RvVideo_RunInfo,
            RvVideo_LoopStart,
            RvVideo_PartSeed,
            RvVideo_PartPromptEditor,
            RvVideo_LoopCalc,
            RvVideo_LoopKeepCalc,
            RvImage_LoopImageSelector,
            RvLogic_LoopStart,
            RvLogic_LoopEnd,
            RvLogic_LoopIteration,
            RvLogic_LoopControl,
        ]

        return node_list


async def comfy_entrypoint() -> EclipseExtension:
    return EclipseExtension()
