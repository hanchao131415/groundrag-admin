"""
Locust load test for GroundRAG Admin.

Design doc acceptance criterion: "Five concurrent demonstration users
cannot crash the application; excess expensive work is rejected predictably."

Usage:
    locust -f locustfile.py --host=http://localhost:8000

Test scenarios:
  1. Anonymous: status + health endpoints (lightweight)
  2. Authenticated: knowledge search (medium)
  3. Authenticated: RAG chat (heavy — gated by readiness)
"""

import random

from locust import HttpUser, between, task


RAG_QUESTIONS = [
    "什么是RAG？",
    "如何构建知识库？",
    "向量检索和关键词检索有什么区别？",
    "FAISS索引的优缺点是什么？",
    "如何保证检索结果的准确性？",
    "部门权限隔离是如何实现的？",
    "文档解析支持哪些格式？",
    "如何处理Excel表格数据？",
]


class RAGStatusUser(HttpUser):
    """Simulates monitoring/health-check traffic."""
    weight = 2
    wait_time = between(5, 15)

    @task
    def check_status(self):
        self.client.get("/api/v1/rag/status", name="GET /rag/status")

    @task
    def check_health(self):
        self.client.get("/api/v1/health/ready", name="GET /health/ready")


class KnowledgeSearchUser(HttpUser):
    """Simulates authenticated knowledge search traffic."""
    weight = 3
    wait_time = between(3, 10)

    def on_start(self):
        response = self.client.post(
            "/api/v1/base/access_token",
            json={"username": "admin", "password": "admin123"},
            name="POST /login",
        )
        if response.status_code == 200:
            self.token = response.json().get("data", {}).get("access_token", "")
        else:
            self.token = None

    @task
    def search_knowledge(self):
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        question = random.choice(RAG_QUESTIONS)
        self.client.post(
            "/api/v1/rag/search",
            json={"query": question, "top_k": 5},
            headers=headers,
            name="POST /rag/search",
        )

    @task
    def list_knowledge_bases(self):
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        self.client.get(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            name="GET /rag/knowledge-bases",
        )


class RAGChatUser(HttpUser):
    """Simulates RAG chat traffic — the heaviest endpoint."""
    weight = 1
    wait_time = between(8, 20)

    def on_start(self):
        response = self.client.post(
            "/api/v1/base/access_token",
            json={"username": "admin", "password": "admin123"},
            name="POST /login",
        )
        if response.status_code == 200:
            self.token = response.json().get("data", {}).get("access_token", "")
        else:
            self.token = None

    @task
    def ask_question(self):
        if not self.token:
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        question = random.choice(RAG_QUESTIONS)
        self.client.post(
            "/api/v1/rag/chat",
            json={"question": question, "top_k": 3},
            headers=headers,
            name="POST /rag/chat",
        )
