from functools import wraps

from fastapi.responses import JSONResponse


def _error(status, detail):
    return JSONResponse(status_code=status, content={"detail": detail})


def swallow(fn):
    @wraps(fn)
    def inner(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except LookupError:
            return _error(404, "not found")
        except ValueError as error:
            return _error(400, f"invalid {error}")
        except Exception:
            return _error(500, "something broke")

    return inner
