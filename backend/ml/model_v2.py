"""자격 추출기 v2 구성 요소 (2026-12-03, docs/ml/embedding_comparison.md).

실험(ml/experiment_embedding.py)과 사이트 추출(ml/extract.py)이 같은 코드를 쓴다. Django에 의존하지 않는다.
- 문장 특징: 문장 TF-IDF · 앞뒤 2문장(문맥) TF-IDF · 로컬 문장 임베딩(sentence-transformers) · 자격 구간 표시
- 조건 유형: TF-IDF / 임베딩 / 결합 + 키워드 규칙 먼저(T2)
- 사업 분류: 공고 본문 TF-IDF / 문장 임베딩 평균 / 결합 / 분야별 대표 벡터 유사도
- 값 변환 V2: 값사전 정규화 + 문장 속 여러 값 (ml/experiment_macro.py의 V2와 같은 규칙)
임베딩은 로컬 모델만 쓴다(API 호출 없음). 모델 파일은 처음 쓸 때 Hugging Face 캐시에 내려받는다.
"""
from __future__ import annotations

import re

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier

from ml import value_dict as VD

RANDOM_STATE = 20261116
CONTEXT = 2
EMBEDDING_MODELS = {  # 키 → (모델 이름, 입력 접두어)
    "e5": ("intfloat/multilingual-e5-small", "query: "),
    "kure": ("nlpai-lab/KURE-v1", ""),
    "bge": ("BAAI/bge-m3", ""),
}
CATEGORY_DESCRIPTIONS = {  # 분야 대표 벡터용 설명문 (분야 이름을 풀어 쓴 것)
    "C01": "해외 전시회·박람회 참가, 수출상담회, 해외 바이어 발굴과 해외 영업 활동 지원",
    "C02": "해외 시장조사, 진출 전략 수립, 일반 컨설팅 지원",
    "C03": "해외 법무, 세무, 회계 자문 지원",
    "C04": "특허 출원, 지식재산권 보호, 시험·분석 지원",
    "C05": "해외 규격 인증 취득 지원 (CE, FDA, 할랄 등)",
    "C06": "해외 홍보, 온라인 광고, 마케팅 지원",
    "C07": "브랜드 개발과 브랜드 관리 지원",
    "C08": "제품 디자인, 포장 디자인 개발 지원",
    "C09": "홍보 동영상 제작 지원",
    "C10": "수출 서류 대행, 해외 현지 등록·법인 설립 지원",
    "C11": "수출 역량 강화 교육, 무역 실무 교육 지원",
    "C12": "통역, 번역 지원",
    "C13": "국제 운송, 해외 물류비 지원",
    "C14": "무역보험, 수출 보증 지원",
    "C15": "관세 대응, 통관·원산지 관련 지원 패키지",
}

# ---------------------------------------------------------------- 문맥·자격 구간

SECTION_START = re.compile(r"(신청\s*자격|지원\s*자격|참가\s*자격|참여\s*자격|지원\s*대상|신청\s*대상|참여\s*대상|모집\s*대상|"
                           r"신청\s*제외|지원\s*제외|제외\s*대상|참여\s*제한|신청\s*제한|지원\s*제한)")
SECTION_END = re.compile(r"(지원\s*내용|지원\s*규모|지원\s*사항|사업\s*내용|신청\s*방법|접수\s*방법|신청\s*기간|접수\s*기간|제출\s*서류|"
                         r"구비\s*서류|선정\s*(?:절차|방법|기준)|평가\s*(?:절차|방법|기준)|추진\s*일정|문의|유의\s*사항|기타\s*사항)")


def section_flags(lines: list[str]) -> list[int]:
    """소제목(40자 이하 줄) '신청 자격·지원 대상·제외' 아래 문장인지. 다른 소제목이 나오면 끝난다."""
    flags, inside = [], False
    for line in lines:
        short = len(line.strip()) <= 40
        if short and SECTION_START.search(line):
            inside = True
        elif short and SECTION_END.search(line):
            inside = False
        flags.append(int(inside))
    return flags


def context_rows(lines: list[str]) -> list[dict]:
    """줄 목록 → 분류기 입력 (문장 · 앞뒤 2문장 · 자격 구간 표시)."""
    flags = section_flags(lines)
    return [{"x": t, "ctx": lines[max(0, i - CONTEXT):i] + lines[i + 1:i + 1 + CONTEXT], "flag": f}
            for i, (t, f) in enumerate(zip(lines, flags))]


# ---------------------------------------------------------------- 임베딩

class Embedder:
    """정규화된 로컬 문장 임베딩. cache(text → 벡터)에 있으면 계산하지 않는다."""
    _loaded: dict = {}

    def __init__(self, key: str, cache: dict | None = None):
        self.key = key
        self.name, self.prefix = EMBEDDING_MODELS[key]
        self.cache = cache if cache is not None else {}

    def model(self):
        if self.name not in Embedder._loaded:
            from sentence_transformers import SentenceTransformer
            m = SentenceTransformer(self.name, device="cpu")
            m.max_seq_length = 256
            Embedder._loaded[self.name] = m
        return Embedder._loaded[self.name]

    def encode(self, texts: list[str]) -> np.ndarray:
        return self.model().encode([self.prefix + t for t in texts], batch_size=64, normalize_embeddings=True,
                                   convert_to_numpy=True, show_progress_bar=False).astype(np.float32)

    def __call__(self, texts: list[str]) -> np.ndarray:
        missing = sorted({t for t in texts if t not in self.cache})
        if missing:
            for t, v in zip(missing, self.encode(missing)):
                self.cache[t] = v
        return np.stack([self.cache[t] for t in texts]) if texts else np.zeros((0, 1), dtype=np.float32)


def mean_embedding(embed: Embedder, groups: list[list[str]]) -> np.ndarray:
    flat = sorted({t for g in groups for t in g})
    vec = dict(zip(flat, embed(flat))) if flat else {}
    dim = next(iter(vec.values())).shape[0] if vec else len(embed([" "])[0])
    out = np.zeros((len(groups), dim), dtype=np.float32)
    for i, g in enumerate(groups):
        if g:
            out[i] = np.mean([vec[t] for t in g], axis=0)
    return out


# ---------------------------------------------------------------- 문장·조건 분류기

def _tfidf(max_features: int) -> TfidfVectorizer:
    return TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2, sublinear_tf=True, max_features=max_features)


class TextModel:
    """로지스틱 회귀(class_weight=balanced). 특징: tfidf / emb / 둘 다, 문맥(context=True)이면 앞뒤 문장·자격 구간 표시를 더한다.
    입력 rows: {"x": 문장, "ctx": [앞뒤 문장], "flag": 0/1}. 임베딩 모델 객체는 저장하지 않고 이름만 저장한다."""

    def __init__(self, tfidf: bool = True, emb: str | None = None, weight: float = 1.0, context: bool = False,
                 C: float = 4.0, max_features: int = 60000):
        self.tfidf, self.emb, self.weight, self.context, self.C, self.max_features = tfidf, emb, weight, context, C, max_features
        self.embedder: Embedder | None = None

    def describe(self) -> dict:
        return {"tfidf": self.tfidf, "embedding": EMBEDDING_MODELS[self.emb][0] if self.emb else None,
                "prefix": EMBEDDING_MODELS[self.emb][1] if self.emb else None, "weight": self.weight if self.emb else None,
                "context": self.context, "C": self.C}

    def __getstate__(self):
        state = dict(self.__dict__)
        state["embedder"] = None
        return state

    def set_embedder(self, embedder: Embedder | None) -> "TextModel":
        self.embedder = embedder
        return self

    def _embed(self) -> Embedder:
        if self.embedder is None:
            self.embedder = Embedder(self.emb)
        return self.embedder

    def features(self, rows: list[dict], fit: bool = False):
        parts = []
        xs = [r["x"] for r in rows]
        if self.tfidf:
            if fit:
                self.tv = _tfidf(self.max_features).fit(xs)
            parts.append(self.tv.transform(xs))
            if self.context:
                cs = [" ".join(r["ctx"]) for r in rows]
                if fit:
                    self.tc = _tfidf(self.max_features).fit(cs)
                parts.append(self.tc.transform(cs))
        if self.emb:
            embed = self._embed()
            parts.append(sparse.csr_matrix(embed(xs) * self.weight) if self.tfidf else embed(xs) * self.weight)
            if self.context:
                nb = mean_embedding(embed, [r["ctx"] for r in rows]) * self.weight
                parts.append(sparse.csr_matrix(nb) if self.tfidf else nb)
        if self.context:
            flag = np.array([[float(r["flag"])] for r in rows], dtype=np.float32)
            parts.append(sparse.csr_matrix(flag) if self.tfidf else flag)
        if self.tfidf:
            return sparse.hstack(parts, format="csr")
        return np.hstack(parts)

    def fit(self, rows: list[dict], y: list[str]) -> "TextModel":
        self.clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=self.C, random_state=RANDOM_STATE)
        self.clf.fit(self.features(rows, fit=True), y)
        self.classes_ = self.clf.classes_
        return self

    def predict_proba(self, rows: list[dict]) -> np.ndarray:
        return self.clf.predict_proba(self.features(rows))

    def predict(self, rows: list[dict]) -> np.ndarray:
        return self.clf.predict(self.features(rows))


def select_type_rules(rows: list[dict], types: list[str]) -> dict[str, list[tuple[str, float]]]:
    """키워드 규칙(T2): 학습 조건에서 정밀도 0.8 이상·맞힌 사례 2건 이상인 키워드 (experiment_macro와 같다)."""
    rules: dict[str, list[tuple[str, float]]] = {}
    for t in types:
        for w in VD.TYPE_KEYWORDS.get(t, []):
            hits = [r for r in rows if VD.keyword_hit(w, r["x"])]
            tp = sum(1 for r in hits if r["y"] == t)
            if tp >= 2 and tp / len(hits) >= 0.8:
                rules.setdefault(t, []).append((w, tp / len(hits)))
    return rules


def apply_type_rules(text: str, rules: dict) -> str | None:
    best = None
    for t, words in rules.items():
        ps = [p for w, p in words if VD.keyword_hit(w, text)]
        if ps and (best is None or max(ps) > best[0]):
            best = (max(ps), t)
    return best[1] if best else None


# ---------------------------------------------------------------- 사업 분류 (다중 라벨)

N_CATEGORIES = 15
CATEGORIES = [f"C{i:02d}" for i in range(1, N_CATEGORIES + 1)]


def finalize_categories(pred: np.ndarray, scores: np.ndarray) -> np.ndarray:
    for i in range(len(pred)):  # 공고마다 최소 1개 분류
        if not pred[i].any():
            pred[i, int(scores[i].argmax())] = 1
    return pred


class CategoryModel:
    """공고 본문 → 분야. 입력 docs: {"x": 본문, "lines": [줄]}.
    kind: tfidf / emb(문장 임베딩 평균) / both. input='section'이면 '지원내용' 구간(§7 설정).
    thresholds: 분야별 임계값 배열. rules: 희귀 분류 키워드 {분야: [(단어, 최소 횟수)]}, rule_mode none/union/rules."""

    def __init__(self, kind: str = "tfidf", emb: str | None = None, weight: float = 1.0, C: float = 16.0,
                 input: str = "full", threshold: float = 0.3):
        self.kind, self.emb, self.weight, self.C, self.input = kind, emb, weight, C, input
        self.thresholds = np.full(N_CATEGORIES, threshold)
        self.rules: dict = {}
        self.rule_mode = "none"
        self.embedder: Embedder | None = None

    def describe(self) -> dict:
        return {"kind": self.kind, "embedding": EMBEDDING_MODELS[self.emb][0] if self.emb else None,
                "prefix": EMBEDDING_MODELS[self.emb][1] if self.emb else None, "weight": self.weight if self.emb else None,
                "C": self.C, "input": self.input, "rule_mode": self.rule_mode,
                "thresholds": [round(float(t), 3) for t in self.thresholds]}

    def __getstate__(self):
        state = dict(self.__dict__)
        state["embedder"] = None
        return state

    def set_embedder(self, embedder):
        self.embedder = embedder
        return self

    def _text(self, doc: dict) -> str:
        return (VD.support_section(doc["x"]) or doc["x"]) if self.input == "section" else doc["x"]

    def features(self, docs: list[dict], fit: bool = False):
        parts = []
        if self.kind in ("tfidf", "both"):
            texts = [self._text(d) for d in docs]
            if fit:
                self.tv = _tfidf(60000).fit(texts)
            parts.append(self.tv.transform(texts))
        if self.kind in ("emb", "both"):
            if self.embedder is None:
                self.embedder = Embedder(self.emb)
            m = mean_embedding(self.embedder, [d["lines"] for d in docs]) * self.weight
            parts.append(sparse.csr_matrix(m) if parts else m)
        return sparse.hstack(parts, format="csr") if len(parts) > 1 else parts[0]

    def fit(self, docs: list[dict], Y: np.ndarray) -> "CategoryModel":
        self.present = [j for j in range(N_CATEGORIES) if 0 < Y[:, j].sum() < len(Y)]
        clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=self.C, random_state=RANDOM_STATE)
        self.clf = OneVsRestClassifier(clf).fit(self.features(docs, fit=True), Y[:, self.present])
        return self

    def scores(self, docs: list[dict]) -> np.ndarray:
        out = np.zeros((len(docs), N_CATEGORIES))
        out[:, self.present] = self.clf.predict_proba(self.features(docs))
        return out

    def rule_pred(self, docs: list[dict]) -> np.ndarray:
        out = np.zeros((len(docs), N_CATEGORIES), dtype=int)
        for i, d in enumerate(docs):
            t = self._text(d)
            for c, words in self.rules.items():
                if any(VD.keyword_hit(w, t) >= k for w, k in words):
                    out[i, CATEGORIES.index(c)] = 1
        return out

    def predict_from_scores(self, docs: list[dict], s: np.ndarray) -> np.ndarray:
        pred = (s >= self.thresholds[None, :]).astype(int)
        if self.rules and self.rule_mode != "none":
            rp = self.rule_pred(docs)
            rare = [CATEGORIES.index(c) for c in VD.RARE_CATEGORIES]
            pred[:, rare] = rp[:, rare] if self.rule_mode == "rules" else np.maximum(pred[:, rare], rp[:, rare])
        return finalize_categories(pred, s)

    def predict(self, docs: list[dict]) -> np.ndarray:
        return self.predict_from_scores(docs, self.scores(docs))


class PrototypeCategoryModel(CategoryModel):
    """분야별 대표 벡터 = 정규화(그 분야 학습 공고 문장 평균) + 분야 설명문 임베딩, 다시 정규화.
    점수 = 공고 문장과 대표 벡터의 최대 코사인 유사도. 학습 파라미터는 대표 벡터와 임계값뿐이다."""

    def __init__(self, emb: str, threshold: float = 0.8):
        super().__init__(kind="proto", emb=emb, threshold=threshold)

    def fit(self, docs: list[dict], Y: np.ndarray) -> "PrototypeCategoryModel":
        if self.embedder is None:
            self.embedder = Embedder(self.emb)
        means = mean_embedding(self.embedder, [d["lines"] for d in docs])
        desc = self.embedder([CATEGORY_DESCRIPTIONS[c] for c in CATEGORIES])
        protos = []
        for j in range(N_CATEGORIES):
            v = desc[j].copy()
            if Y[:, j].sum():
                m = means[Y[:, j] == 1].mean(axis=0)
                v = v + m / (np.linalg.norm(m) or 1.0)
            protos.append(v / (np.linalg.norm(v) or 1.0))
        self.protos = np.stack(protos).astype(np.float32)
        self.present = list(range(N_CATEGORIES))
        return self

    def scores(self, docs: list[dict]) -> np.ndarray:
        if self.embedder is None:
            self.embedder = Embedder(self.emb)
        out = np.zeros((len(docs), N_CATEGORIES))
        for i, d in enumerate(docs):
            if d["lines"]:
                out[i] = (self.embedder(d["lines"]) @ self.protos.T).max(axis=0)
        return out


# ---------------------------------------------------------------- 값 변환 V2 (experiment_macro.value_conditions V2와 같다)

VERDICT_TYPES = ("A01", "A02", "A03", "A04")


def dict_expr(cond_type: str, kind: str, text: str) -> dict | None:
    exclude = kind == "제외"
    if cond_type in ("A02", "A03"):
        regions = VD.regions_in(text)
        if regions:
            return {"atom": "hq_region" if cond_type == "A02" else "site_region", "op": "in", "value": regions}
        if "전국" in text and not exclude:
            return {"true": 1}
        return None
    if cond_type == "A01":
        tokens = VD.company_tokens(text, kind)
        return {"atom": "company_type", "op": "in", "value": tokens} if tokens else None
    if cond_type == "A04":
        if exclude and any(k in text for k in VD.EXCLUDED_INDUSTRY):
            return {"atom": "industry", "op": "in", "value": ["사행·유흥 등 지원제외업종"]}
        if exclude and "비제조" in text:
            return {"not": {"atom": "industry", "op": "in", "value": ["제조업"]}}
        tags = VD.industry_tags(text)
        return {"atom": "industry", "op": "in", "value": tags} if tags else None
    return None


def region_atom(text: str) -> str:
    if any(k in text for k in ("본사", "본점", "주된 사무소", "주사무소")) and not any(k in text for k in ("공장", "사업장", "지사", "연구소")):
        return "hq_region"
    return "site_region"


def value_conditions_v2(cond_type: str, kind: str, text: str) -> list[tuple[str, dict, str]]:
    """(조건 유형, 판정식, 그룹). A01~A04 문장에서는 지역·기업 유형·업종 값을 모두 뽑는다. 지역 필수 조건은 한 그룹(REGION)."""
    from ml.extract import build_expr  # 순환 import 방지

    if cond_type not in VERDICT_TYPES:
        return [(cond_type, build_expr(cond_type, kind, text), cond_type)]
    out = []
    regions = VD.regions_in(text)
    if regions:
        out.append(("A02" if region_atom(text) == "hq_region" else "A03", {"atom": region_atom(text), "op": "in", "value": regions}, "REGION"))
    tokens = VD.company_tokens(text, kind)
    if tokens:
        out.append(("A01", {"atom": "company_type", "op": "in", "value": tokens}, "A01"))
    expr = dict_expr("A04", kind, text)
    if expr:
        out.append(("A04", expr, "A04"))
    if out:
        return out
    expr = dict_expr(cond_type, kind, text) or build_expr(cond_type, kind, text)
    return [(cond_type, expr, "REGION" if cond_type in ("A02", "A03") else cond_type)]
