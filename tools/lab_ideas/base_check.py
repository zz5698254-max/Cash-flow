"""對照：現行策略主打那組原封不動，用來確認實驗室算得和以前的回測一樣。"""
META = {"name": "現行策略（對照）", "why": "確認實驗室的成交、成本、停損算法和原本的回測一致", "from": "現行策略"}


def entry(c):
    return (-1, c.base[1], None) if c.base and c.i == c.base[0] else None
