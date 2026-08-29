"""支持 python -m smaetf 调用

用法:
    python -m smaetf configs/default.yaml
    python -m smaetf update-data
    python -m smaetf.data.pipeline
"""
import sys

if len(sys.argv) >= 2 and sys.argv[1] in ("update-data", "data"):
    from smaetf.data.pipeline import main as pipeline_main

    sys.argv = [sys.argv[0], *sys.argv[2:]]
    pipeline_main()
else:
    from smaetf.cli import app

    app()
