import sys

if len(sys.argv) > 1 and sys.argv[1] in {"readiness", "parallel", "review", "review-eval"}:
    from .cli import main
else:
    from .desktop import main

raise SystemExit(main())
