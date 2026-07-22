"""
Reranker 精排模块（bge-reranker cross-encoder）

为什么需要 reranker（解决向量检索的精度/召回权衡）：
- 向量检索(bi-encoder)：query/doc 分别编码再算相似度，快但糙，语义相近但实际无关的会混入
- reranker(cross-encoder)：query/doc 拼一起编码，慢但准，能精确判断真实相关性
- 标准：向量+BM25 宽松召回(不漏) → RRF融合 → MMR去重 → rerank精排(去噪+排序) → topK

================= cross-encoder vs bi-encoder（核心原理） =================
【bi-encoder 双塔模型】如 bge-embedding、text2vec
  query ──encoder──> 向量 q
  doc   ──encoder──> 向量 d        # doc 向量可离线全部算好存进向量库
  相关性 = cosine(q, d)
  - 优点：doc 向量预计算 + FAISS 近似最近邻，全库检索毫秒级
  - 缺点：q、d 编码时彼此看不到，无法建模细粒度词级交互 → 精度有限
【cross-encoder 交叉模型】如 bge-reranker（本模块）
  输入 = "[CLS] query [SEP] doc [SEP]"，整体喂进一个 transformer
  query 和 doc 的 token 在 self-attention 中充分交互 → 输出一个相关性分数
  - 优点：精度高，能判断真实相关性（去噪能力远强于 bi-encoder）
  - 缺点：每个 (query,doc) 对都要单独 forward，无法预计算，O(N) 次推理
  ⇒ 只能用在【精排】：候选已被粗排缩到几十条，否则太慢
=========================================================================

v2: 使用 transformers 原生加载，绕过 FlagEmbedding 在 Windows CPU 上的 0xC0000005 崩溃。

为什么不直接用官方 FlagEmbedding 库：
  - FlagEmbedding 的 FlagReranker 底层同样是 transformers，但它会额外触发一些
    C 扩展/编译算子路径，在 Windows + 纯 CPU 环境下偶发 0xC0000005（内存访问违规），
    进程直接被操作系统杀死，Python 层根本捕获不到异常。
  - 绕过办法：直接用 transformers 的 AutoModelForSequenceClassification 加载
    同一个权重（bge-reranker 本质就是一个 num_labels=1 的 SequenceClassification 模型），
    调用方式等价，结果与 FlagReranker(normalize=True) 完全一致，但更稳。

对应《真实RAG全貌》③检索子系统。
"""

# logging：标准库日志，模块级 logger 以"模块名"为名，方便在全局日志配置里按模块过滤级别
import logging
# typing.List：类型提示，声明文档列表类型，便于 IDE 提示与静态检查
from typing import List

# LangChain 的 Document 类型：RAG 全链路统一用它承载数据（page_content + metadata）
from langchain_core.documents import Document

# 建一个本模块专属 logger；__name__ 形如 "rag_modules.reranker"，日志可按模块名精确控制
logger = logging.getLogger(__name__)


class Reranker:
    """bge-reranker cross-encoder 精排器（transformers 原生，CPU 版）。

    职责：给定一个 query 和若干候选 Document，输出按相关性重排后的 Document 列表，
    并把分数写入每个文档的 metadata['rerank_score'] 供下游/调试使用。

    说明：本类是"有状态的重型对象"——模型加载慢、占内存（约 1.1GB），因此应作为
    单例在应用启动时加载一次，之后多次复用（RAG pipeline 里共享同一个实例）。
    """

    # __slots__：固定实例允许的属性，禁止动态新增属性。
    # 好处：① 节省内存（不为每个实例建 __dict__）；② 拼错属性名会立刻报错，避免隐式 bug。
    __slots__ = ("tokenizer", "model", "_device")

    def __init__(self, model_name: str = "BAAI/bge-reranker-base", llm=None, cache_dir: str | None = None):
        """加载 reranker 模型与 tokenizer 到 CPU。

        为什么默认 bge-reranker-base（而不是 large）：
          - base 参数量小、速度快，单 CPU 机器上几十条候选秒级即可排完，企业内部 RAG 够用；
          - large 精度略高但约 2.2GB 内存、推理慢一倍，性价比不如升级召回策略。

        Args:
            model_name: HuggingFace 模型 ID 或本地路径（默认官方 base 版，约 1.1GB 内存）。
            llm: 历史遗留的兼容参数，本类不使用 LLM（rerank 是模型自身出分，不调生成式 LLM）。
        """
        logger.info(f"加载 bge-reranker: {model_name} (transformers 原生, CPU)")

        # torch 与 transformers 在这里才 import（而非文件顶部），属于"延迟导入"：
        # ① 让本模块 import 时更轻、更快；② 调用方若没装 torch 也能 import 本模块（仅在实际实例化时报错）。
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        # tokenizer：把文本切成模型能吃的 token id 序列。bge-reranker 用的是类 BERT 的 tokenizer。
        self.tokenizer = AutoTokenizer.from_pretrained(model_name, cache_dir=cache_dir)
        # 加载模型：bge-reranker 本质是一个 num_labels=1 的 SequenceClassification 模型，
        # 对每个 (query, doc) 输出一个标量 logit = 该 pair 的相关性得分（未归一化）。
        self.model = AutoModelForSequenceClassification.from_pretrained(
            model_name,
            cache_dir=cache_dir,
            dtype=torch.float32,  # CPU 上用 float32 最稳（fp16 在 CPU 上支持差且慢）
        )
        self._device = torch.device("cpu")
        # 显式移到 CPU，避免 device_map 强制引入 accelerate 依赖。
        self.model.to(self._device)
        # 切到推理模式：关闭 dropout 等训练期行为，保证打分稳定可复现。
        self.model.eval()

        logger.info("reranker 加载完成 (CPU, 约 1.1GB 内存)")

    def rerank(self, query: str, docs: List[Document], top_n: int = None) -> List[Document]:
        """对候选文档精排，按 cross-encoder 相关性分数降序返回。

        整体流程（4 步）：
          1. 构造 (query, doc) 文本对；
          2. 分批 tokenize + forward，得到每个 pair 的 logit；
          3. sigmoid 归一化为 [0,1] 的相关性概率分；
          4. 按分数降序排序，写回 metadata，截取 top_n 返回。

        Args:
            query: 用户查询文本。
            docs: 候选文档列表（通常来自上游召回+融合+去重，已收敛到几十条以内）。
            top_n: 只返回前 N 个；None 表示全部返回（顺序已排好）。

        Returns:
            按分数降序排列的 Document 列表；每条的 metadata['rerank_score'] 已写入分数。
        """
        # 边界：空候选直接返回，避免后续 tokenize 报错或返回脏数据。
        if not docs:
            return []

        scores = self.compute_score(query, docs)

        # ---------------- 排序 ----------------
        # zip(docs, scores)：把文档和它的分数两两配对成 (doc, score) 元组列表。
        # key=lambda x: x[1]：按元组的第 2 项（分数）排序。
        # reverse=True：降序——最相关的排最前。
        ranked = sorted(zip(docs, scores), key=lambda x: x[1], reverse=True)
        # 把分数写回每个文档的 metadata，供下游（如最终排序权重）或调试/可观测性使用。
        # round(...,4)：保留 4 位小数，够用且日志/传输更干净。
        for doc, score in ranked:
            doc.metadata["rerank_score"] = round(float(score), 4)

        # 打印 top5 的来源与分数，便于排查"为什么这条排前面/没排上"。source 可能缺失则显示 '?'。
        logger.info(f"  [Rerank] {len(docs)}候选 → 分数: "
                    f"{[(d.metadata.get('source', '?')[:12], round(s, 3)) for d, s in ranked[:5]]}")
        # ranked 是 (doc, score) 元组列表，这里只取 doc 部分，丢弃已写进 metadata 的分数。
        result = [d for d, _ in ranked]
        # top_n 截断：传了就返回前 N 个，没传(None)就返回全部（顺序仍是降序）。
        return result[:top_n] if top_n else result

    def compute_score(self, query: str, docs: List[Document]) -> List[float]:
        """批量计算 query 与候选文档的归一化相关性分数。"""
        if not docs:
            return []

        import torch

        pairs = [[query, document.page_content] for document in docs]
        scores: List[float] = []
        for start in range(0, len(pairs), 16):
            inputs = self.tokenizer(
                pairs[start:start + 16],
                padding=True,
                truncation=True,
                return_tensors="pt",
                max_length=512,
            )
            inputs = {key: value.to(self._device) for key, value in inputs.items()}
            with torch.no_grad():
                batch_scores = torch.sigmoid(self.model(**inputs).logits.squeeze(-1)).tolist()
            if isinstance(batch_scores, float):
                batch_scores = [batch_scores]
            scores.extend(float(score) for score in batch_scores)
        return scores
