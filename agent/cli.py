"""Shared CLI flags for optional LangGraph investigation."""
import argparse

from .workflow import investigate


def bounded_seconds(value):
    seconds = float(value)
    if not 1 <= seconds <= 900:
        raise argparse.ArgumentTypeError("expected 1 to 900 seconds")
    return seconds


def add_model_flags(parser):
    parser.add_argument("--request-timeout", type=bounded_seconds, default=180, help="Seconds per model request (1-900)")
    parser.add_argument("--seconds", type=bounded_seconds, help="Total budget (1-900 seconds, default 600 for LangGraph or 60 for baseline)")
    parser.add_argument("--agent",choices=("deterministic","langgraph"),default="deterministic",
                        help="Choose baseline or real LLM-generated hypotheses and verification")
    parser.add_argument("--model",help="Downloaded local model, or OpenAI model name")
    parser.add_argument("--provider",choices=("local","openai"),default="local")
    parser.add_argument("--allow-external-model",action="store_true",
                        help="Explicitly authorize approved sanitized evidence to OpenAI")
    parser.add_argument("--allow-fallback",action="store_true",
                        help="If model execution fails, label output as deterministic fallback")


def run_investigation(bundle,args,alert_id=None,max_calls=16,seconds=None):
    if seconds is None:
        seconds = args.seconds if args.seconds is not None else (600 if args.agent=="langgraph" else 60)
    if args.agent=="deterministic":
        return investigate(bundle,alert_id,args.model,max_calls,seconds)
    from .llm_graph import investigate_llm,ModelFailure
    try:
        if not args.model and args.provider=="local":
            raise ModelFailure("Specify --model YOUR_DOWNLOADED_MODEL for local inference.")
        return investigate_llm(bundle,args.model or "gpt-4o",provider=args.provider,
                               allow_external=args.allow_external_model,alert_id=alert_id,
                               max_calls=max_calls,seconds=seconds,request_timeout=args.request_timeout,allow_fallback=args.allow_fallback)
    except ModelFailure as exc:
        # ModelFailure messages are deliberately sanitized; no raw SDK errors or keys.
        raise SystemExit(f"AI investigation not completed: {exc}") from None
