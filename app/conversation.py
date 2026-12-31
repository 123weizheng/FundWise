"""Offline-only greetings. Never used in DeepSeek conversations."""

import re

GREETINGS = [
    "你好呀！有什么想问的，直接说就好。",
    "我在呢，您慢慢说。",
    "在的，您想聊点什么？",
]
SOCIAL = {
    "thanks": "不客气，能帮到您就好！",
    "bye": "再见，祝您办理顺利！",
    "help": "我可以帮您弄清楚退休后能不能提取公积金、需要带什么材料，以及线上怎么申请。您也可以直接说说遇到了什么问题。",
    "ack": "好的，有需要再问我就行。",
    "lost": "没关系，您可以先说说最想解决的事。比如，是想知道能不能取，还是已经在办、遇到了困难？",
}
PATTERNS = {
    "hello": r"(?:你[们]?好|您好|哈[喽啰罗]|嗨|嗨喽|在吗|在不|在不在|有人吗|早上好|早安|上午好|中午好|下午好|晚上好|hi|hey|hello|你好在吗|你好你好)[呀啊哇呢嘛么吗哈]*",
    "thanks": r"(?:好的?|明白了|知道了)?(?:谢谢|多谢|感谢|辛苦了|谢了|谢啦|非常感谢)(?:你|您|啦|哈|了|啊|的帮助|的解答)*",
    "bye": r"再见|拜拜|回头聊|bye",
    "help": r"你是谁|你能做什么|你能帮我什么|我想问个事|你能干什么|你是干什么的|你有什么功能|怎么用|帮我一下|介绍一下自己|能帮我吗|我想咨询一下|我想问一下|我想咨询|请问|公积金怎么咨询",
    "ack": r"好的|好哒|明白了|知道了|了解了|懂了|ok|收到",
    "lost": r"我?(?:不太懂|有点迷糊|不知道怎么问|没听懂|没懂|没看懂|不懂|不知道从哪开始)",
}


def social_intent(text):
    clean = re.sub(r"[\s，,。.!！?？~～、👋🙂😊🙏]+", "", text).lower()
    return next((k for k, pat in PATTERNS.items() if re.fullmatch(pat, clean)), None)


def smalltalk(kind, state, cfg, emit=None):
    n = state.get("hello_count", 0)
    if kind == "hello":
        state["hello_count"] = n + 1
        fallback = GREETINGS[n % len(GREETINGS)]
    else:
        fallback = SOCIAL[kind]
    return fallback
