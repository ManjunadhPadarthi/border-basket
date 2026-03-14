# BorderBasket — Phase 2: Trust & Verification Layer

## Overview
Build the trust infrastructure on top of Phase 1 MVP. This phase adds flight ticket verification via OCR and aviation APIs, receipt verification, the full dispute resolution system, and the secure in-app chat with content filtering.

## Tech Stack Additions
- OCR: Tesseract or PaddleOCR for document parsing
- Aviation APIs: AviationStack API + FlightAware API integration
- ML classifier for chat content filtering
- Elasticsearch for enhanced search

## Services to Build / Extend

### 1. Verification Service (NEW)
Full flight ticket verification pipeline:
- Upload handler: accept PDF/image of flight confirmation (max 3 files)
- OCR extraction: passenger name, flight number, departure city, arrival city, departure date/time, booking reference (PNR)
- Name matching: passenger name vs government ID, fuzzy match >95% threshold
- Aviation API integration:
  - AviationStack API: real-time flight schedules, status, route data
  - FlightAware API: flight tracking and schedule verification
  - IATA codes database validation for airline and airport codes
- Date validation: flight must be 24h-30 days in future when listing
- Duplicate PNR check: no two accounts can use the same PNR
- Automated approval if all checks pass, manual review queue for edge cases
- Post-departure tracking:
  - Auto-mark trip as IN_TRANSIT
  - Track flight status via API for cancellations/delays
  - Trigger traveler to confirm handoff within 48h of arrival
  - Escalate to dispute team if no confirmation after 48h

Purchase receipt verification:
- Receipt/invoice photo upload within 24h of purchase
- OCR extraction: store name, item name, price, date
- Price validation: must be within 20% of agreed request value
- Flag trip if receipt not uploaded within 24h

### 2. Secure Chat Service (NEW)
In-app messaging system with real-time content filtering:

Message infrastructure:
- WebSocket-based real-time messaging
- Message persistence with full history
- Read receipts and typing indicators
- Image upload directly in app (not external links)
- In-app location picker for meeting points

Content filtering (client + server side):
- Phone numbers: regex on all formats (+91-XXXXX, 07XXX, (123) 456-7890, etc.)
- WhatsApp/Telegram links: wa.me, t.me, whatsapp, telegram, @username
- External URLs: any http://, https://, www. not on BorderBasket domain
- Email addresses: anything@anything.com pattern
- Social media handles: @username for Instagram, Twitter/X, Snapchat, TikTok
- Bank/payment details: IBAN, account number, sort code, UPI, GPay, PayPal, Venmo, CashApp
- Off-platform payment phrases: "pay me directly", "send cash", "bank transfer", "outside the app"
- Physical addresses: blocked until escrow confirmed and handoff scheduled

Strike system:
- 1st violation: message blocked, in-app warning
- 2nd violation: message blocked, formal warning notification, chat flagged for admin
- 3rd violation: chat suspended 24h, transaction on hold, admin review
- 4th violation: account suspended, all transactions frozen

Allowed content:
- Item description, size, weight, packaging preferences
- Product reference images uploaded in-app
- Meeting location via in-app location picker
- Delivery fee negotiation via platform offer/accept flow
- Customs rules and packaging questions

### 3. Dispute Service (NEW)
Full dispute resolution engine:

Dispute triggers:
- Item not received
- Wrong item delivered
- Damaged item
- Customs seized
- Traveler no-show
- Requester no-show

Resolution process:
- Dispute filing within 24h of expected handoff, funds frozen
- 48-hour evidence collection window for both parties
- Automated AI review: analyze evidence against transaction data, resolve clear-cut cases
- Human review escalation for complex cases (72h target)
- Binding decision: full refund, partial refund, or full release to Traveler
- One appeal per transaction to senior Trust Team

Auto-collected evidence:
- All in-app chat messages with timestamps
- Flight ticket and PNR verification records
- Purchase receipt
- QR code scan log
- GPS coordinates of both parties at exchange
- Item photos at handoff
- Transaction history and trust scores

### 4. Search Service (NEW)
- Elasticsearch integration for trip and product request search
- Full-text search on item names, descriptions, routes
- Geo-based search by city pairs
- Date range filtering
- Faceted search by trust tier, price range, item category
- Real-time index updates on trip/request creation

## Database Additions
- Chat messages table with sender, receiver, content, filtered flag, timestamps
- Chat violations table tracking strikes per user
- Disputes table with status, evidence links, resolution, timeline
- Verification records table for flight tickets and receipts
- Search index sync tables
