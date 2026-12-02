.PHONY: install backend frontend test drill

install:
	cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
	cd frontend && npm ci

backend:
	cd backend && ./run.sh

frontend:
	cd frontend && npm run dev

test:
	cd backend && .venv/bin/python -m pytest tests/ -q

# 模板实例责任预检端到端演练：自动起后端（独立演练库，端口 8011），
# 复现“甲填25天→回执截断→上限更正60→旧原文不可读→凭旧证据登记→
# 篡改证据挂起→恢复后同提交重发幂等→旧/新模板45天对照”，产物在 scenario-output/。
drill:
	bash scripts/run_drill.sh
