import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings  # noqa: E402
from app.health.checks import build_default_health_registry  # noqa: E402


async def main() -> int:
    settings = get_settings()
    registry = build_default_health_registry()
    results = await registry.run_all(settings)
    output = [item.model_dump() for item in results]
    print(json.dumps({"environment": settings.environment, "checks": output}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
