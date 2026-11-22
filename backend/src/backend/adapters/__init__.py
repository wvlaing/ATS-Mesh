import pkgutil
from importlib import import_module

from backend.adapters.base import Adapter

# Will change this to a dictionary if I ever stop adding new adapters, but for the time being this is more convenient


for info in pkgutil.walk_packages(__path__, f"{__name__}."):
    if not info.ispkg:
        import_module(info.name)

ADAPTERS: dict[str, type[Adapter]] = {
    cls.__module__.rsplit(".", 1)[-1]: cls for cls in Adapter.__subclasses__()
}
