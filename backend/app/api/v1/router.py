from fastapi import APIRouter

# Reserved for the exact 18 business endpoints documented in D2 BAB 3.3.
# Do not add alternative resource paths without an approved architecture decision.
api_router = APIRouter(prefix="/api/v1")
