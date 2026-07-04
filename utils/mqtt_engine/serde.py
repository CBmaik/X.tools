"""JSON 序列化：优先 orjson，不可用时回退 stdlib json。"""

try:
    import orjson

    USING_ORJSON = True

    def loads(data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        return orjson.loads(data)

    def dumps(obj, *, ensure_ascii=True, indent=None):
        option = 0
        if indent:
            option |= orjson.OPT_INDENT_2
        return orjson.dumps(obj, option=option).decode("utf-8")

except ImportError:
    import json

    USING_ORJSON = False

    def loads(data):
        return json.loads(data)

    def dumps(obj, *, ensure_ascii=True, indent=None):
        return json.dumps(obj, ensure_ascii=ensure_ascii, indent=indent)


def using_orjson():
    return USING_ORJSON
