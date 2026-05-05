

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

engine = create_engine(
     "sqlite+libsql:///embedded.db",
     connect_args={
         "sync_url": "libsql://coll-972a72faabe64a418a54b4518fd994de-mayson.aws-ap-south-1.turso.io",
         "auth_token": "eyJhbGciOiJFZERTQSIsInR5cCI6IkpXVCJ9.eyJpYXQiOjE3Nzc5NzgxNjUsInAiOnsicm9hIjp7Im5zIjpbIjAxOWRmN2MxLWMxMDEtNzdkYi04ZWJjLTg0M2I2NDQxNjMzNyJdfSwicnciOnsibnMiOlsiMDE5ZGY3YzEtYzEwMS03N2RiLThlYmMtODQzYjY0NDE2MzM3Il19fSwicmlkIjoiNzUxMmNjZTUtM2QxZi00MjczLWFiN2EtZDY1OWU4ZGFlNDY3In0.xO9Nq5i88kiTSuUmn7SnH2NJzXeGbaSDe9xAiKwvEBcAjPPrAot0tXZ7ArTtmGpbg10huzmw11N2a5utAMz3Dw",
     },
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)
Base = declarative_base()

