"""
方言标签映射 (Dialect Labels)

支持 9 种方言/语言变体:
  - 0: 普通话 (Mandarin)
  - 1: 粤语 (Cantonese)
  - 2: 四川话 (Sichuanese)
  - 3: 闽南话 (Minnan / Hokkien)
  - 4: 上海话 (Shanghainese)
  - 5: 客家话 (Hakka)
  - 6: 赣语 (Gan)
  - 7: 湘语 (Xiang)
  - 8: 河南话 (Henanese)
"""

# 方言ID → 方言名称
DIALECT_ID_TO_NAME = {
    0: "普通话 (Mandarin)",
    1: "粤语 (Cantonese)",
    2: "四川话 (Sichuanese)",
    3: "闽南话 (Minnan / Hokkien)",
    4: "上海话 (Shanghainese)",
    5: "客家话 (Hakka)",
    6: "赣语 (Gan)",
    7: "湘语 (Xiang)",
    8: "河南话 (Henanese)",
}

# 方言名称 → 方言ID
DIALECT_NAME_TO_ID = {v: k for k, v in DIALECT_ID_TO_NAME.items()}

# 方言简称映射
DIALECT_SHORT_NAME_TO_ID = {
    "mandarin": 0, "cmn": 0, "zh": 0, "普通话": 0,
    "cantonese": 1, "yue": 1, "粤语": 1, "广东话": 1,
    "sichuanese": 2, "sichuan": 2, "四川话": 2, "四川": 2,
    "minnan": 3, "hokkien": 3, "闽南话": 3, "闽南": 3, "台语": 3,
    "shanghainese": 4, "wu": 4, "上海话": 4, "吴语": 4,
    "hakka": 5, "kejia": 5, "客家话": 5, "客家": 5,
    "gan": 6, "赣语": 6, "江西话": 6,
    "xiang": 7, "湘语": 7, "湖南话": 7,
    "henanese": 8, "henan": 8, "河南话": 8, "河南": 8,
}

# 方言数量
NUM_DIALECTS = len(DIALECT_ID_TO_NAME)


def get_dialect_id(name: str) -> int:
    """根据方言名称获取方言ID"""
    name_lower = name.lower().strip()
    if name_lower in DIALECT_SHORT_NAME_TO_ID:
        return DIALECT_SHORT_NAME_TO_ID[name_lower]
    # 模糊匹配
    for key, val in DIALECT_SHORT_NAME_TO_ID.items():
        if key in name_lower or name_lower in key:
            return val
    # 默认返回普通话
    return 0


def get_dialect_name(dialect_id: int) -> str:
    """根据方言ID获取方言名称"""
    return DIALECT_ID_TO_NAME.get(dialect_id, "未知方言")


def print_dialect_info():
    """打印所有支持的方言信息"""
    print("=" * 50)
    print("讯飞星火方言语音识别 - 支持的方言")
    print("=" * 50)
    for did, name in DIALECT_ID_TO_NAME.items():
        print(f"  [{did}] {name}")
    print("=" * 50)


if __name__ == "__main__":
    print_dialect_info()
    # 测试
    print("\n测试:")
    print(f"  '粤语' → ID: {get_dialect_id('粤语')}")
    print(f"  'shanghainese' → ID: {get_dialect_id('shanghainese')}")
    print(f"  ID 3 → Name: {get_dialect_name(3)}")
