# 產出 wordinfo.json：候選目標字的字頻與釋義（設計文件 §5 步驟 1、3；§6.3）。
# 收錄條件：3–7 字母、純字母、zipf 字頻 >= 3.0、WordNet 有釋義、ECDICT 有中文翻譯——
# 目標字必須「常見且查得到釋義」，bonus 判定另走完整 ENABLE，不經這份資料。
# 字頻：wordfreq（Apache-2.0，僅建置期）；英文釋義：WordNet 3.0 via NLTK（WordNet License，條文全文見 index.html 關於區）；
# 中文釋義：ECDICT（MIT）為簡體，以 OpenCC s2twp 轉為台灣正體。
# 收錄條件跟「選哪一句釋義」刻意分開：收錄的字集一變，產生器的候選順序就跟著變、500 關全部重排；
# 只改選法則只動 def／zh 兩個欄位，關卡版面一格都不會動。
import csv
import json
import os
import re

import nltk
from opencc import OpenCC
from wordfreq import zipf_frequency

nltk.download("wordnet", quiet=True)
from nltk.corpus import wordnet as wn

here = os.path.dirname(__file__)

# ECDICT 詞性標記 → WordNet 詞性
POS = {
    "n": "n", "pl": "n",
    "v": "v", "vt": "v", "vi": "v", "vbl": "v",
    "a": "a", "adj": "a",
    "ad": "r", "adv": "r",
}  # fmt: skip
POS_RE = re.compile(r"([a-z]+)\.")
# ECDICT exchange 欄的變化形代碼，依詞性分開列：KICKS 當動詞講時只該註明「第三人稱單數」
FORMS = {
    "v": {"p": "過去式", "d": "過去分詞", "i": "現在分詞", "3": "第三人稱單數"},
    "n": {"s": "複數"},
    "a": {"r": "比較級", "t": "最高級"},
}

# 規則選出來仍不像話的字，人工寫 { word: { def?, zh? } }，缺的那一半照規則走。多半是 WordNet 不收的
# 功能詞（ITS、WHO、CAN 只查得到同形的縮寫或罕用名詞）與排名最前的義項太冷門的字（SOIL、CLUB）。
with open(os.path.join(here, "gloss-overrides.json")) as f:
    OVERRIDES = json.load(f)

# word → (義項行清單, { 變化形代碼: 字 })。同一個字有大小寫兩筆時以先出現的那筆為準。
ecdict = {}
with open(os.path.join(here, "data", "ecdict.csv"), newline="") as f:
    for row in csv.DictReader(f):
        w = row["word"].lower()
        if w in ecdict or not w.isalpha():
            continue
        # translation 欄以字面 "\n" 分隔多個詞性義項（§6.3）。跳過 "abbr." 行：像 ages/acts/tho 這類字形的
        # 第一行是專有名詞縮寫（如「聲控遙測系統」），顯示在查詞卡上完全誤導；整欄都是縮寫義的字形
        # 直接不收，等同「查不到中文」而退出目標字候選。
        lines = [s.strip() for s in (row["translation"] or "").split("\\n")]
        lines = [s for s in lines if s and not s.startswith("abbr.")]
        if lines:
            exchange = (x.split(":", 1) for x in row["exchange"].split("/") if ":" in x)
            ecdict[w] = (lines, dict(exchange))


def line_pos(line):
    m = POS_RE.match(line)
    return POS.get(m[1]) if m else None


# 某個詞性的中文義項行；[計]／[醫]／[化] 這類領域術語行沒有詞性標記，自然不會中選
def zh_line(w, pos):
    return next((s for s in ecdict.get(w, ([],))[0] if line_pos(s) == pos), None)


def wn_pos(synset):
    return synset.pos().replace("s", "a")  # s = 衛星形容詞


# 英文取「最常用」的義項，回傳 (synset, 該義項用的是哪個原形)。WordNet 的 synsets() 永遠名詞排最前面，
# 直接取第一個的話 SEE 是主教轄區、LET 是恐怖組織、ARE 是面積單位。排序鍵依序是：
#   1. 不是專有名詞／縮寫（NICE 的法國城市、ADD 的過動症）——全大寫的盤面分不出來，玩家會信以為真
#   2. 該詞性查得到中文，卡片上兩句才湊得成對
#   3. SemCor 標註次數（lemma.count()）
#   4. 次數相同（多半都是 0）時，偏好 ECDICT 第一行的詞性
# 全部打平時 max() 取最前面的，等於退回 WordNet 自己的順序。
def pick_sense(w):
    # wn.morphy() 只給一個原形，SAW 會停在 saw、查不到 see，所以要用列出全部的 _morphy()
    forms = {w}.union(*(wn._morphy(w, p) for p in "nvar"))
    first_pos = line_pos(ecdict[w][0][0])
    senses = []
    for synset in wn.synsets(w):
        pos = wn_pos(synset)
        for lemma in synset.lemmas():
            base = lemma.name().lower()
            if base not in forms:
                continue
            has_zh = bool(zh_line(base, pos) or zh_line(w, pos))
            key = (lemma.name().islower(), has_zh, lemma.count(), pos == first_pos)
            senses.append((key, synset, base))
    if not senses:
        return None
    _, synset, base = max(senses, key=lambda x: x[0])
    return synset, base


# 中文跟著英文那個義項走（同詞性、同原形），兩句才是在講同一個意思：SAVE 的英文是「拯救」，中文不能還停在
# 第一行的「n. 救球」；SAW 的英文是 see 的過去式，中文就不能是「鋸」。變化形優先用原形的中文並註明是哪一形
# ——ECDICT 自己替變化形寫的那行多半是冷門術語（BARS「馬齒齦」、COPS「繞絲軸」、ONES「燒錄軟體」）。
def pick_zh(w, pos, base):
    if base != w and (line := zh_line(base, pos)):
        exchange = ecdict[base][1]
        names = [n for c, n in FORMS.get(pos, {}).items() if exchange.get(c) == w]
        return f"{cc.convert(line)}（{base}的{'和'.join(names) or '變化形'}）"
    lines = ecdict[w][0]
    line = zh_line(w, pos) or next((s for s in lines if not s.startswith("[")), lines[0])
    return cc.convert(line)


# NLTK 切 gloss 時會把例句的出處與標點殘留在釋義尾巴（"roused to anger; - Mark Twain"、"...; e.g.,"）
# 每段空白只有一種吃法，不然連續的 "; ; ;" 會指數級回溯
GLOSS_TAIL_RE = re.compile(r"\s*(?:;\s*(?:-\s*[A-Z][^;]*|(?:or|e\.g\.,)\s*)?)+$|,$")

cc = OpenCC("s2twp")
info = {}
with open(os.path.join(here, "data", "enable1.txt")) as f:
    for line in f:
        w = line.strip()
        if not (3 <= len(w) <= 7 and w.isalpha()):
            continue
        z = zipf_frequency(w, "en")
        if z < 3.0:
            continue
        if w not in ecdict or not (sense := pick_sense(w)):
            continue
        synset, base = sense
        info[w] = {
            "z": round(z, 2),
            "def": GLOSS_TAIL_RE.sub("", synset.definition()),
            "zh": pick_zh(w, wn_pos(synset), base),
            **OVERRIDES.get(w, {}),
        }

# 打錯字的覆寫不會有任何症狀，只會安靜地沒生效
if unknown := OVERRIDES.keys() - info.keys():
    raise SystemExit(f"gloss-overrides.json 有非候選字：{sorted(unknown)}")

with open(os.path.join(here, "data", "wordinfo.json"), "w") as f:
    json.dump(info, f, indent=0, sort_keys=True, ensure_ascii=False)
print(f"wordinfo.json：{len(info)} 個候選目標字")
