# Pause a running queue for a read-only video preview.

import threading
from dataclasses import dataclass, field
from uuid import uuid4

MAX_REQUEST_BYTES = 8 * 1024 * 1024


@dataclass
class Review:
    packet: dict
    client_id: str
    event: threading.Event = field(default_factory=threading.Event)
    action: str | None = None


class ReviewBroker:
    # Only display data and per-queue tokens cross the worker/server thread boundary.

    def __init__(self):
        self._lock = threading.Lock()
        self._pending = {}

    def begin(self, packet, *, client_id, prompt_id, node_id, workflow_id):
        review = Review({**packet, "token": uuid4().hex, "prompt_id": prompt_id,
                         "node_id": node_id, "workflow_id": workflow_id, "status": "waiting"}, client_id)
        with self._lock:
            self._pending[review.packet["token"]] = review
        return review

    def pending(self, client_id, workflow_id):
        with self._lock:
            return [r.packet for r in self._pending.values()
                    if r.client_id == client_id and r.packet["workflow_id"] == workflow_id and r.action is None]

    def decide(self, *, token, prompt_id, client_id, action, texts=None):
        if action not in {"continue", "cancel"}:
            raise ValueError("Choose Continue or Cancel.")
        with self._lock:
            review = self._pending.get(token)
            if (review is None or review.action is not None or review.client_id != client_id
                    or review.packet["prompt_id"] != prompt_id):
                return False
            if action == "continue" and texts is not None:
                raise ValueError("This preview is read-only. Continue sends the original values.")
            review.action = action
            review.event.set()
        return True

    def close(self, review):
        with self._lock:
            self._pending.pop(review.packet["token"], None)

    def wait(self, review, check_interrupt):
        try:
            while not review.event.wait(.1):
                check_interrupt()
            check_interrupt()
            if review.action == "cancel":
                from comfy.model_management import InterruptProcessingException

                raise InterruptProcessingException()
            return {**review.packet, "status": "continued"}
        finally:
            self.close(review)


broker = ReviewBroker()


def review_fingerprint(paused, hidden):
    return getattr(hidden, "unique_id", False) if paused else False


def wait_for_review(packet, hidden):
    from comfy.model_management import throw_exception_if_processing_interrupted
    from comfy_execution.utils import get_executing_context
    from server import PromptServer

    server = getattr(PromptServer, "instance", None)
    client_id = getattr(server, "client_id", None)
    context = get_executing_context()
    if context is None or not client_id:
        raise ValueError("Pause requires a ComfyUI client. Disable Pause for unattended runs.")
    node_id = str(hidden.unique_id)
    if hidden.dynprompt is not None:
        node_id = str(hidden.dynprompt.get_display_node_id(node_id))
    workflow_id = (hidden.extra_pnginfo or {}).get("workflow", {}).get("id")
    review = broker.begin(packet, client_id=client_id, prompt_id=context.prompt_id,
                          node_id=node_id, workflow_id=workflow_id)
    try:
        server.send_sync("eclipse-advanced.prompt-review", review.packet, client_id)
        return broker.wait(review, throw_exception_if_processing_interrupted)
    finally:
        broker.close(review)
        server.send_sync("eclipse-advanced.prompt-review", {
            "token": review.packet["token"], "prompt_id": context.prompt_id,
            "node_id": node_id, "workflow_id": workflow_id, "status": "closed",
        }, client_id)
