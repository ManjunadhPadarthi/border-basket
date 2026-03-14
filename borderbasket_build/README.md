# BorderBasket — AI Build System

Multi-agent AI software company that builds the entire BorderBasket platform using MetaGPT + Claude Opus 4.6.

## Architecture Document → AI Agents → Working Code

```
BorderBasket_Architecture_Document.docx
                │
                ▼
    ┌───────────────────────┐
    │   Phase Requirements  │  (requirements/*.md)
    │   Detailed specs per  │
    │   service per phase   │
    └───────────┬───────────┘
                │
                ▼
    ┌───────────────────────────────────────────────────┐
    │              MetaGPT Agent Team                    │
    │                                                    │
    │   Alice (Product Manager)                          │
    │     → Writes PRD, competitive analysis             │
    │     → Defines user stories and acceptance criteria  │
    │                                                    │
    │   Bob (Architect)                                  │
    │     → System design, API contracts                 │
    │     → Data models, sequence diagrams               │
    │     → Technology decisions                          │
    │                                                    │
    │   Eve (Project Manager)                            │
    │     → Task breakdown and work packages             │
    │     → Dependencies and sequencing                  │
    │                                                    │
    │   Alex (Engineer)                                  │
    │     → Writes all source code                       │
    │     → Code review and refactoring                  │
    │     → Bug fixes                                    │
    │                                                    │
    │   Edward (QA Engineer)                             │
    │     → Writes test suites                           │
    │     → Runs tests, debugs failures                  │
    └───────────────────────┬───────────────────────────┘
                            │
                            ▼
                    ./workspace/
                 (Generated codebase)
```

## Phases

| Phase | Name | What Gets Built | Timeline |
|-------|------|-----------------|----------|
| 1 | **MVP** | User, Trip, Request, Escrow, Handoff, Notification, Rating services | Weeks 1-3 |
| 2 | **Trust** | Flight verification (OCR + aviation APIs), Secure chat, Disputes, Search | Weeks 4-5 |
| 3 | **Scale** | Delivery Agent layer, 6-layer chargeback prevention, Fraud detection | Weeks 6-8 |
| 4 | **Growth** | Insurance, Traveler loans, B2B marketplace, AI support, Admin dashboard | Weeks 9-12 |

## Setup

```bash
# 1. Install MetaGPT
cd ../MetaGPT
pip install -e .

# 2. Configure API key
# Edit ../MetaGPT/config/config2.yaml — set your Anthropic API key
# Or edit ../MetaGPT/.env and set LLM_API_KEY

# 3. Run a phase
cd ../borderbasket_build
python run_phase1_mvp.py          # Phase 1 only
python run_all.py                  # All phases
python run_all.py --phase 1 2     # Phases 1 and 2
```

## Investment Budget

Each phase runs with a $10 budget cap (configurable in run scripts). Claude Opus 4.6 pricing:
- Input: $5/M tokens
- Output: $25/M tokens

Estimated cost per phase: $3-8 depending on complexity.

## Output

Generated code lands in `./workspace/` with:
- Full source code for all microservices
- Database models and migrations
- API endpoint definitions
- Test suites
- Documentation (PRDs, system design, API docs)
- Sequence diagrams and data flow diagrams

## Monitoring

Watch the terminal output as each agent works:
1. **Product Manager** analyzes requirements → outputs PRD
2. **Architect** designs system → outputs API specs, data models
3. **Project Manager** breaks work → outputs task list
4. **Engineer** writes code → outputs source files
5. **QA Engineer** writes tests → outputs test results
