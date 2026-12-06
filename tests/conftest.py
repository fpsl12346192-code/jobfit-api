import os

# app.db는 import 시점에 엔진을 만든다(연결은 하지 않음). .env가 없어도 테스트가 import되도록 기본값을 둔다.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:5432/test")
