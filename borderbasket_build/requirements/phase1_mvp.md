# BorderBasket — Phase 1: MVP (Core Platform)

## Product Overview
BorderBasket is a peer-to-peer cross-border marketplace connecting Travelers (people flying between countries) with Requesters (people who want products from other countries). Travelers earn $20-$200 per trip using unused luggage space. Requesters access products from any country at a fraction of shipping costs. The platform charges 10-15% commission per transaction.

## Tech Stack (Mandatory)
- **Backend**: Python FastAPI microservices
- **Database**: PostgreSQL (via SQLAlchemy + Alembic migrations)
- **Cache**: Redis for sessions and caching
- **Auth**: JWT + refresh tokens with 2FA support
- **File Storage**: AWS S3 interface (use boto3)
- **API Gateway**: FastAPI with middleware for rate limiting and auth
- **Messaging**: Kafka-compatible event bus (use aiokafka)
- **Frontend**: Next.js 14 (App Router) + Tailwind CSS + shadcn/ui

## Microservices to Build

### 1. User Service
- User registration with email/phone + password
- OTP verification for phone numbers (Twilio integration interface)
- Profile management: full name, date of birth, country, profile photo
- Government ID upload endpoint (passport/national ID front + back)
- Selfie upload for facial matching
- KYC status tracking: PENDING, APPROVED, REJECTED, MANUAL_REVIEW
- Trust Score system (0-100) with tiers:
  - New User (0-40): small requests only <$50
  - Verified (41-70): requests up to $500, can list trips
  - Trusted (71-90): priority matching, 3-day escrow hold
  - Elite (91-100): instant matching, lowest fees, 24h hold
- Trust score factors: identity verification (+20), completed transactions (+2), positive reviews (+1), disputes lost (-10), cancelled trips (-3), negative reviews (-2)
- JWT authentication with refresh token rotation
- 2FA support via TOTP

### 2. Trip Service
- Trip creation: route (origin city → destination city), travel date, available luggage capacity (kg), item size limits
- Flight ticket upload endpoint (PDF/image, max 3 files)
- Trip listing with status: PENDING_VERIFICATION, ACTIVE, IN_TRANSIT, COMPLETED, CANCELLED
- Route search: filter by date range, origin city, destination city
- Sort by trust score and price
- Trip card data: traveler first name, photo, trust score, past deliveries, travel date, route
- Lock trip listing 6 hours before departure
- Mark trip as IN_TRANSIT after departure time

### 3. Request Service
- Product request creation: item name, description, estimated value, reference photos, destination address, max budget
- Matching engine: match requests to trips by route and date
- Traveler browsing: see requests matching their route
- Delivery fee proposal by Traveler with platform fair pricing suggestion (based on weight + route)
- 48-hour negotiation window
- Acceptance flow: Requester accepts offer → escrow charged → both parties locked in
- Request statuses: OPEN, MATCHED, ACCEPTED, IN_TRANSIT, DELIVERED, COMPLETED, DISPUTED, CANCELLED

### 4. Escrow Service
- Payment holding using Stripe Connect interface
- Virtual accounts per transaction — funds isolated
- Multi-currency support
- Payment flow stages:
  - Request accepted → charge Requester (item cost + delivery fee + platform fee)
  - Successful handoff → release to Traveler minus 10-15% commission
  - Dispute filed → all funds frozen
  - Failed/cancelled → refund to Requester within 3-5 business days
- Transaction limits:
  - First transaction: max $300
  - After 1 successful: up to $1,000
  - After 3 successful: unlimited
  - Single trip cap: $10,000 total

### 5. Handoff Service
- QR code generation for in-person exchange
- 6-digit PIN generation sent via SMS to Requester
- QR code valid for 2 hours only
- GPS coordinate logging at exchange (both parties within 100m)
- Photo upload at handoff (item being handed over)
- Timestamp and device fingerprint recording
- Post-handoff 24-hour confirmation window
- Auto-confirm and release escrow after 24h if no action
- Meeting location within 5km of destination airport (configurable)

### 6. Notification Service
- Push notifications via Firebase Cloud Messaging interface
- SMS via Twilio interface
- Email via SendGrid interface
- Real-time alerts for: trip updates, request matches, escrow events, handoff reminders, dispute updates

### 7. Rating Service
- Post-handoff review prompts for both parties
- Star rating (1-5) + text review
- Trust score recalculation on each new rating
- Average rating display on profiles

## Database Schema Requirements
- Users table with KYC fields, trust_score, tier
- Trips table linked to users, with flight details and status
- Requests table with item details, budget, status
- Transactions/Escrow table with payment states
- Handoffs table with QR codes, GPS, timestamps, photos
- Ratings table with bidirectional reviews
- Notifications table for delivery tracking
- Use UUID primary keys throughout
- Proper foreign key relationships
- Created/updated timestamps on all tables

## API Design
- RESTful JSON APIs
- OpenAPI/Swagger documentation
- Proper HTTP status codes
- Request validation with Pydantic models
- Pagination on all list endpoints
- Auth middleware on protected routes
- Rate limiting middleware
- CORS configuration

## Event-Driven Architecture
- Publish events on: user verified, trip created, request matched, escrow locked, handoff completed, dispute filed
- Kafka topics per service domain
- Async event consumers for cross-service communication

## Security Requirements
- Password hashing with bcrypt
- JWT with short expiry (15 min access, 7 day refresh)
- Input sanitization
- SQL injection prevention via ORM
- Rate limiting per IP and per user
- HTTPS only
- Secrets in environment variables, never in code
