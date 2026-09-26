"""逐规则输入读取审计。读取不是消费：由调用方核对真实 XML 差异。

路径以 tuple 保存，避免自由锚中的点号被当作层级分隔符。包装器仅用于
观测规则读取，标量保持原类型（尤其 false / 0），不改变用户输入。
"""
from __future__ import annotations


class Reads:
    def __init__(self):
        self.paths = set()

    def wrap(self, value, path=()):
        if isinstance(value, dict):
            return ReadDict(value, self, path)
        if isinstance(value, list):
            return ReadList(value, self, path)
        self.paths.add(path)
        return value


class ReadDict(dict):
    def __init__(self, value, reads, path):
        super().__init__(value)
        self.reads, self.path = reads, path

    def __getitem__(self, key):
        return self.reads.wrap(super().__getitem__(key), self.path + (str(key),))

    def get(self, key, default=None):
        return self[key] if key in self else default

    def items(self):
        for key in self:
            yield key, self[key]

    def values(self):
        for key in self:
            yield self[key]


class ReadList(list):
    def __init__(self, value, reads, path):
        super().__init__(value)
        self.reads, self.path = reads, path

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        actual = index if index >= 0 else len(self) + index
        return self.reads.wrap(super().__getitem__(index), self.path + (str(actual),))

    def __iter__(self):
        for i in range(len(self)):
            yield self[i]


def without_leaf(elements, path):
    """浅复制路径上的容器；置空而不移位，保持列表中其他字段的身份。"""
    if not path:
        return None
    key, *rest = path
    if isinstance(elements, list):
        result = list(elements)
        index = int(key)
        result[index] = without_leaf(elements[index], rest)
    else:
        result = dict(elements)
        result[key] = without_leaf(elements[key], rest)
    return result
