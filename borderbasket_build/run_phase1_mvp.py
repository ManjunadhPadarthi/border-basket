"""
BorderBasket Phase 1 — MVP: Core Platform
==========================================
Uses generate_repo with focused requirement.
"""

import sys
sys.path.insert(0, "/Users/manjunadhpadarthi/Desktop/border-basket/MetaGPT")

from metagpt.software_company import generate_repo

IDEA = (
    "Build BorderBasket - a P2P cross-border marketplace. "
    "Tech: Python FastAPI microservices, PostgreSQL, Redis, Kafka, Next.js 14. "
    "Build 7 services: "
    "1) User Service (registration, JWT auth, KYC, trust scores 0-100), "
    "2) Trip Service (trip listing with routes, flight ticket upload, search by city/date), "
    "3) Request Service (product requests, route-based matching engine, fee negotiation), "
    "4) Escrow Service (Stripe Connect, payment holds, commission 10-15%), "
    "5) Handoff Service (QR code exchange, PIN verification, GPS logging within 100m, photo evidence), "
    "6) Notification Service (push/SMS/email via Firebase/Twilio/SendGrid), "
    "7) Rating Service (star ratings, trust score recalculation). "
    "All services communicate via Kafka events. "
    "PostgreSQL with UUID PKs, SQLAlchemy, Alembic migrations. "
    "RESTful APIs with Pydantic, OpenAPI docs, pagination, rate limiting. "
    "Build the full Next.js 14 frontend with Tailwind and shadcn/ui."
)


def build_phase1():
    print("=" * 60)
    print("  PHASE 1 — MVP: BorderBasket Core Platform")
    print("  Model: Claude Opus 4.6")
    print("=" * 60)

    project_path = generate_repo(
        idea=IDEA,
        investment=20.0,
        n_round=30,
        code_review=True,
        run_tests=False,
        implement=True,
        project_name="borderbasket",
    )

    print("\n" + "=" * 60)
    print("PHASE 1 — MVP BUILD COMPLETE")
    print(f"Output: {project_path}")
    print("=" * 60)

    return project_path


if __name__ == "__main__":
    build_phase1()
