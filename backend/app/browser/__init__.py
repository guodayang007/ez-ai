"""浏览器层。

camoufox 库在导入时用 `platformdirs.user_cache_dir("camoufox")` 决定浏览器、字体、geoip 的位置（macOS 上是
~/Library/Caches/camoufox），且没有配置项。这里在任何 camoufox 模块导入之前把该目录重定向到项目内的
`config.CAMOUFOX_DIR`，与本机环境隔离。其他应用名的缓存目录不受影响。
"""
import platformdirs

from .. import config

_user_cache_dir = platformdirs.user_cache_dir


def _project_cache_dir(appname=None, *args, **kwargs):
    if appname == "camoufox":
        return str(config.CAMOUFOX_DIR)
    return _user_cache_dir(appname, *args, **kwargs)


platformdirs.user_cache_dir = _project_cache_dir
