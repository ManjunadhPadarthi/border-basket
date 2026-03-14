"""
BorderBasket — Multi-Team Incremental Build Orchestrator
=========================================================
Runs 10+ focused teams sequentially, each handling one service.
Each team builds on the previous team's output via generate_repo(inc=True).

Supports two modes:
  --mode standard   Use default MetaGPT generate_repo (TeamLeader + core roles)
  --mode specialist  Use custom specialist teams per phase

Specialist Teams:
  Backend phases (1-9):  TeamLeader + Nova (Systems Architect) + Bob (Architect) + Alex (Engineer) + David (DataAnalyst)
  Frontend phase (10):   TeamLeader + Luna (Visual System) + Kai (Interaction) + Alex (Engineer) + David (DataAnalyst)
  Design phase (11):     TeamLeader + Luna + Aria (Copy) + Kai + Sage (Figma Prompts)

Usage:
    python build_borderbasket.py                          # All 10 phases, standard mode
    python build_borderbasket.py --mode specialist        # All 10 phases with specialists
    python build_borderbasket.py --phase 3                # Run only Phase 3
    python build_borderbasket.py --from 3                 # Resume from Phase 3 onward
    python build_borderbasket.py --phase 11               # Run bonus design phase
    python build_borderbasket.py --phase 3 4 5            # Run specific phases
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "MetaGPT"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from metagpt.software_company import generate_repo

# ---------------------------------------------------------------------------
# Phase requirements — each kept to ~500-800 chars for reliable JSON handling
# ---------------------------------------------------------------------------

PHASE_1_SHARED = (
    "Build the shared foundation for BorderBasket, a P2P cross-border delivery marketplace. "
    "Python FastAPI project. Create: "
    "1) SQLAlchemy base model with UUID primary keys, created_at/updated_at timestamps. "
    "2) Alembic migration setup for PostgreSQL. "
    "3) Kafka event bus helpers using aiokafka (async producer, consumer, event schemas). "
    "4) Redis connection helper for caching. "
    "5) S3 file upload/download helper using boto3. "
    "6) Config management loading from environment variables with pydantic-settings. "
    "7) Shared Pydantic schemas for pagination, error responses, health checks. "
    "Project name: borderbasket."
)

PHASE_2_USER = (
    "Add a User Service to the existing BorderBasket FastAPI project. "
    "Build: registration with email+phone, JWT authentication (15-min access token, 7-day refresh token), "
    "bcrypt password hashing, OTP phone verification, KYC document upload to S3, "
    "profile CRUD endpoints, Trust Score system (0-100 score, 4 tiers: New/Verified/Trusted/Elite), "
    "TOTP two-factor authentication. "
    "Database: users, user_documents, trust_scores tables. "
    "REST endpoints: POST /auth/register, POST /auth/login, POST /auth/refresh, "
    "GET/PUT /users/me, POST /users/kyc, GET /users/{id}/trust-score. "
    "Publish Kafka events on registration and trust score changes."
)

PHASE_3_TRIP = (
    "Add a Trip Service to the existing BorderBasket FastAPI project. "
    "Build: trip creation with origin city, destination city, travel date, available luggage capacity in kg. "
    "Flight ticket upload (PDF or image, max 3 files to S3). "
    "Trip status lifecycle: PENDING_VERIFICATION -> ACTIVE -> IN_TRANSIT -> COMPLETED. "
    "Route search endpoint: filter trips by origin, destination, date range, min capacity. "
    "Auto-lock trip 6 hours before departure (no new requests accepted). "
    "Database: trips, trip_documents tables with foreign key to users. "
    "REST endpoints: POST /trips, GET /trips, GET /trips/{id}, PUT /trips/{id}/status. "
    "Publish Kafka events on trip creation and status changes."
)

PHASE_4_REQUEST = (
    "Add a Request Service to the existing BorderBasket FastAPI project. "
    "Build: product delivery request CRUD (item name, description, weight, budget, destination). "
    "Reference photo upload to S3. "
    "Matching engine: match requests to trips by route + date + capacity. "
    "Rank matches by trust score (40% weight), delivery fee (30%), travel date proximity (30%). "
    "Fee negotiation: requester proposes fee, traveler counter-offers, 48h negotiation window. "
    "Acceptance flow: when both agree, trigger escrow creation via Kafka event. "
    "Database: requests, request_photos, matches, negotiations tables. "
    "REST endpoints: POST /requests, GET /requests, POST /requests/{id}/match, "
    "POST /negotiations, PUT /negotiations/{id}/respond."
)

PHASE_5_ESCROW = (
    "Add an Escrow Service to the existing BorderBasket FastAPI project. "
    "Build: Stripe Connect integration for payment escrow. "
    "Escrow operations: lock funds, release to traveler, refund to requester, freeze for dispute. "
    "Virtual account per transaction using Stripe PaymentIntents. "
    "Commission calculation: 10% base, scaling to 15% for high-risk transactions. "
    "Progressive transaction limits based on trust tier: $300 (New), $1000 (Verified), unlimited (Trusted+). "
    "Multi-currency support with automatic conversion. "
    "Stripe webhook handler for payment events. "
    "Database: escrow_accounts, transactions, commissions tables. "
    "REST endpoints: POST /escrow/create, POST /escrow/{id}/release, POST /escrow/{id}/refund, "
    "POST /webhooks/stripe."
)

PHASE_6_HANDOFF = (
    "Add a Handoff Service to the existing BorderBasket FastAPI project. "
    "Build: physical item handoff verification system. "
    "QR code generation (unique per transaction, valid for 2 hours) using qrcode library. "
    "6-digit PIN sent via SMS for backup verification. "
    "GPS coordinate logging: both parties submit location, validate within 100-meter radius using haversine. "
    "Photo evidence upload: requester and traveler each upload handoff photos to S3. "
    "Device fingerprint recording for fraud prevention. "
    "24-hour confirmation window after handoff; auto-confirm if no dispute raised. "
    "Database: handoffs, handoff_evidence, gps_logs tables. "
    "REST endpoints: POST /handoffs/initiate, POST /handoffs/{id}/verify-qr, "
    "POST /handoffs/{id}/verify-pin, POST /handoffs/{id}/confirm. "
    "Publish Kafka events on handoff completion."
)

PHASE_7_NOTIFICATION = (
    "Add a Notification Service to the existing BorderBasket FastAPI project. "
    "Build: multi-channel notification delivery system. "
    "Firebase Cloud Messaging integration for push notifications. "
    "Twilio SMS integration for text messages. "
    "SendGrid email integration for transactional emails. "
    "User notification preferences: per-channel opt-in/opt-out settings. "
    "Notification templates for all events: trip updates, match found, escrow locked/released, "
    "handoff reminders, rating requests. "
    "Kafka consumer that listens to events from all other services and dispatches notifications. "
    "Database: notifications, notification_preferences, notification_templates tables. "
    "REST endpoints: GET /notifications, PUT /notifications/preferences, POST /notifications/mark-read."
)

PHASE_8_RATING = (
    "Add a Rating Service to the existing BorderBasket FastAPI project. "
    "Build: dual-party rating system for completed transactions. "
    "Star rating from 1-5 with text review. Both requester and traveler rate each other. "
    "Average rating computation per user. "
    "Trust score recalculation: publish Kafka event after rating to trigger trust score update in User Service. "
    "Review display on user profiles. Rating window: 7 days after handoff confirmation. "
    "Database: ratings table with reviewer_id, reviewee_id, transaction_id, stars, review_text. "
    "REST endpoints: POST /ratings, GET /ratings/user/{user_id}, GET /ratings/transaction/{tx_id}."
)

PHASE_9_GATEWAY = (
    "Add an API Gateway to the existing BorderBasket FastAPI project. "
    "Build: central FastAPI gateway that routes requests to all backend services. "
    "JWT authentication middleware: validate tokens, extract user context, pass to downstream services. "
    "Rate limiting: 100 requests/minute per IP, 1000 requests/minute per authenticated user using Redis. "
    "CORS configuration for web and mobile clients. "
    "OpenAPI/Swagger aggregation: merge all service API docs into one unified spec. "
    "Health check endpoints: GET /health for gateway, GET /health/services for all downstream services. "
    "Request logging and tracing with correlation IDs. "
    "REST prefix routing: /api/v1/users/*, /api/v1/trips/*, /api/v1/requests/*, etc."
)

PHASE_10_FRONTEND = (
    "Add a Next.js 14 frontend to the existing BorderBasket project. "
    "Use App Router, TypeScript, Tailwind CSS, and shadcn/ui components. "
    "Pages: signup/login with JWT, user dashboard showing active trips and requests, "
    "trip listing with search filters and trip creation form, "
    "request creation with photo upload and request browsing, "
    "matching view showing ranked matches and fee negotiation chat, "
    "handoff flow page with QR code scanner, PIN entry, and GPS verification status, "
    "ratings page for submitting and viewing reviews, "
    "profile page with KYC document management and trust score display, "
    "notification center with real-time updates. "
    "Use fetch to call the /api/v1/* gateway endpoints. Responsive mobile-first design."
)

PHASE_11_DESIGN = (
    "Create a complete design system and marketing copy for the BorderBasket marketplace. "
    "Produce: 1) Design tokens in JSON — colors (primary blue #1E40AF, secondary, semantic, neutrals, "
    "dark mode), typography (Inter font, 9-step scale), spacing (8px grid), border-radius tokens. "
    "2) CSS custom properties file mapping all tokens. "
    "3) 30+ component specs: Button, Input, Card, Modal, Table, Tabs, Avatar, Badge, Toast, Alert, "
    "FileUpload, DatePicker — each with all states (default, hover, active, focus, disabled, loading). "
    "4) Landing page copy: hero headline, subheadline, 3 feature blocks, 3 testimonials, 8 FAQs. "
    "5) Five Figma Make prompts (landing, dashboard, form flow, search results, profile page) "
    "each 200-400 words with exact hex colors, pixel measurements, and responsive breakpoints."
)

# ---------------------------------------------------------------------------
# Phase definitions: (name, requirement, investment, n_round)
# ---------------------------------------------------------------------------

PHASES = [
    ("Phase 1: Shared Foundation",       PHASE_1_SHARED,       3.0,  10),
    ("Phase 2: User Service",            PHASE_2_USER,         5.0,  15),
    ("Phase 3: Trip Service",            PHASE_3_TRIP,         5.0,  15),
    ("Phase 4: Request Service",         PHASE_4_REQUEST,      5.0,  15),
    ("Phase 5: Escrow Service",          PHASE_5_ESCROW,       5.0,  15),
    ("Phase 6: Handoff Service",         PHASE_6_HANDOFF,      5.0,  15),
    ("Phase 7: Notification Service",    PHASE_7_NOTIFICATION, 3.0,  10),
    ("Phase 8: Rating Service",          PHASE_8_RATING,       3.0,  10),
    ("Phase 9: API Gateway",             PHASE_9_GATEWAY,      3.0,  10),
    ("Phase 10: Next.js Frontend",       PHASE_10_FRONTEND,    5.0,  15),
    ("Phase 11: Design System & Copy",   PHASE_11_DESIGN,      5.0,  15),
]


def run_phase_standard(phase_num, project_path=None):
    """Run a single phase using standard generate_repo. Returns the updated project_path."""
    idx = phase_num - 1
    name, requirement, investment, n_round = PHASES[idx]

    print(f"\n{'=' * 70}")
    print(f"  STARTING {name}  [standard mode]")
    print(f"  Budget: ${investment} | Rounds: {n_round}")
    print(f"  Project path: {project_path or '(new project)'}")
    print(f"{'=' * 70}\n")

    start = time.time()

    is_first = phase_num == 1 and project_path is None

    result_path = generate_repo(
        idea=requirement,
        investment=investment,
        n_round=n_round,
        project_name="borderbasket" if is_first else "",
        project_path=str(project_path) if project_path else "",
        inc=not is_first,
    )

    elapsed = time.time() - start
    print(f"\n  {name} completed in {elapsed / 60:.1f} minutes")
    print(f"  Output: {result_path}")

    return result_path


def run_phase_specialist(phase_num, project_path=None):
    """Run a single phase using specialist teams. Returns the updated project_path."""
    from metagpt.config2 import config
    from metagpt.context import Context
    from borderbasket_build.specialists.team_builder import (
        get_team_for_phase,
        print_team_roster,
    )

    idx = phase_num - 1
    name, requirement, investment, n_round = PHASES[idx]

    is_first = phase_num == 1 and project_path is None
    p_name = "borderbasket" if is_first else ""
    p_path = str(project_path) if project_path else ""

    config.update_via_cli(p_path, p_name, not is_first, "", 0)
    ctx = Context(config=config)

    print(f"\n{'=' * 70}")
    print(f"  STARTING {name}  [specialist mode]")
    print(f"  Budget: ${investment} | Rounds: {n_round}")
    print(f"  Project path: {project_path or '(new project)'}")

    company = get_team_for_phase(phase_num, context=ctx)
    print_team_roster(company)
    print(f"{'=' * 70}\n")

    start = time.time()

    company.invest(investment)
    asyncio.run(company.run(n_round=n_round, idea=requirement))

    elapsed = time.time() - start
    result_path = ctx.kwargs.get("project_path")
    print(f"\n  {name} completed in {elapsed / 60:.1f} minutes")
    print(f"  Output: {result_path}")

    return result_path


def run_phase(phase_num, project_path=None, mode="standard"):
    """Run a single phase. Returns the updated project_path."""
    if mode == "specialist":
        return run_phase_specialist(phase_num, project_path)
    return run_phase_standard(phase_num, project_path)


def find_existing_project():
    """Look for an existing borderbasket project in the MetaGPT workspace."""
    metagpt_root = Path(__file__).resolve().parent.parent / "MetaGPT"
    candidates = [
        metagpt_root / "workspace" / "borderbasket",
        Path.home() / ".metagpt" / "workspace" / "borderbasket",
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return None


def main():
    parser = argparse.ArgumentParser(
        description="BorderBasket Multi-Team Build Orchestrator"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--phase", nargs="+", type=int, choices=range(1, 12),
        help="Run specific phase(s). E.g. --phase 3 or --phase 3 4 5 or --phase 11"
    )
    group.add_argument(
        "--from", dest="from_phase", type=int, choices=range(1, 12),
        help="Resume from a specific phase onward. E.g. --from 3"
    )
    parser.add_argument(
        "--project-path", type=str, default=None,
        help="Path to existing borderbasket project (for incremental builds)"
    )
    parser.add_argument(
        "--mode", type=str, choices=["standard", "specialist"], default="standard",
        help="Team mode: 'standard' uses generate_repo, 'specialist' uses custom specialist teams"
    )
    args = parser.parse_args()

    if args.phase:
        phase_numbers = sorted(args.phase)
    elif args.from_phase:
        max_phase = 12 if args.from_phase > 10 else 11
        phase_numbers = list(range(args.from_phase, max_phase))
    else:
        phase_numbers = list(range(1, 11))

    project_path = args.project_path or find_existing_project()
    mode = args.mode

    print("=" * 70)
    print("  BORDERBASKET — MULTI-TEAM INCREMENTAL BUILD SYSTEM")
    print("  Powered by MetaGPT + Claude Opus 4.6")
    print(f"  Mode: {mode.upper()}")
    print(f"  Phases to run: {phase_numbers}")
    print(f"  Existing project: {project_path or 'None (starting fresh)'}")

    if mode == "specialist":
        print("\n  SPECIALIST TEAM ROSTER:")
        print("    Nova  | Systems Architect      — Technical blueprints, data architecture, API surfaces")
        print("    Luna  | Visual System Architect — Design tokens, color/type/spacing, 30+ components")
        print("    Aria  | Conversion Copy Architect — Hero copy, features, social proof, FAQ")
        print("    Kai   | Interaction Engineer    — State machines, forms, search, dashboards")
        print("    Sage  | Figma Prompt Translator — Specs → Figma Make prompts")
        print("    Bob   | Architect               — System design, class diagrams")
        print("    Alex  | Engineer                — Full implementation")
        print("    David | Data Analyst             — Data analysis, insights")

    print("=" * 70)

    total_start = time.time()

    for num in phase_numbers:
        try:
            project_path = run_phase(num, project_path, mode=mode)
        except Exception as e:
            print(f"\n  ERROR in Phase {num}: {e}")
            print(f"  Stopping. Resume with: python build_borderbasket.py --from {num} --mode {mode}")
            raise

    total_elapsed = time.time() - total_start
    print(f"\n{'=' * 70}")
    print(f"  ALL PHASES COMPLETE — Total time: {total_elapsed / 60:.1f} minutes")
    print(f"  Output directory: {project_path}")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    main()
