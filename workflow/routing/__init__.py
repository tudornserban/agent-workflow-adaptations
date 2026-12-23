"""Difficulty-aware, origin-scoped, eval-qualified V2 model routing package."""

from workflow.routing.difficulty import (
    DEFAULT_ROLE_TO_TASK_TYPE,
    TASK_TYPES,
    infer_task_type,
    judge_task_difficulty,
)
from workflow.routing.eval_probes import (
    invoke_model_api,
    invoke_model_cli,
    load_probes,
    run_eval_suite,
    score_probe_response,
)
from workflow.routing.local_offload import (
    discover_ollama_models,
    effective_local_offload_status,
    inspect_local_offload,
    record_local_failure,
    record_local_success,
    reset_local_offload,
)
from workflow.routing.registry import (
    evaluate_model_qualification,
    get_qualification_status,
    import_benchmark_snapshot,
    load_merged_registry,
    normalize_origin,
    resolve_eval_store_path,
    resolve_model_alias,
    sync_telemetry_to_eval_store,
)
from workflow.routing.router import select_model

__all__ = [
    "DEFAULT_ROLE_TO_TASK_TYPE",
    "TASK_TYPES",
    "discover_ollama_models",
    "effective_local_offload_status",
    "evaluate_model_qualification",
    "get_qualification_status",
    "import_benchmark_snapshot",
    "infer_task_type",
    "inspect_local_offload",
    "invoke_model_api",
    "invoke_model_cli",
    "judge_task_difficulty",
    "load_merged_registry",
    "load_probes",
    "normalize_origin",
    "record_local_failure",
    "record_local_success",
    "reset_local_offload",
    "resolve_eval_store_path",
    "resolve_model_alias",
    "run_eval_suite",
    "score_probe_response",
    "select_model",
    "sync_telemetry_to_eval_store",
]
