"""End-to-end medicine image identification pipeline."""


def identify_medicine(*args, **kwargs):
    """Lazily import the pipeline entry point."""
    from .identification_pipeline import identify_medicine as run_pipeline

    return run_pipeline(*args, **kwargs)


__all__ = ["identify_medicine"]

__all__ = ["identify_medicine"]
