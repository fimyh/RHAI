# RHAI Product & Engineering Roadmap

## Executive Summary

This roadmap prioritizes improvements based on:

1. Risk reduction (security, privacy, compliance)
2. Core product value for recruiters
3. Scalability and maintainability
4. Advanced AI capabilities

---

# Phase 1 (0-4 Weeks) - Secure the Foundation

## Priority 1: Authentication & Authorization

### Goal
Protect candidate data and prevent unauthorized access.

### Deliverables
- JWT authentication
- Role-Based Access Control (RBAC)
- Recruiter/Admin roles
- Protected API endpoints
- Login screen

### Suggested Technologies
- FastAPI Security
- Microsoft Entra ID
- Auth0
- Keycloak

### Business Impact
Very High

### Technical Impact
Critical

---

## Priority 2: GDPR & Data Governance

### Goal
Handle candidate data responsibly.

### Deliverables
- Candidate deletion workflow
- CV deletion workflow
- Retention policies
- Audit logging
- Consent tracking
- Data export endpoint

### Business Impact
Very High

### Technical Impact
Critical

---

## Priority 3: CI/CD & Code Quality

### Goal
Ensure consistent releases.

### Deliverables
- GitHub Actions pipeline
- Automated tests
- Ruff
- MyPy
- Security scanning
- Build validation

### Success Criteria
- Every PR validated automatically
- Zero manual deployment checks

---

# Phase 2 (1-2 Months) - Improve Candidate Processing

## Priority 4: OCR Support

### Goal
Process scanned CVs and image-based PDFs.

### Recommended Order
1. PaddleOCR
2. Azure Document Intelligence
3. AWS Textract (optional)

### Deliverables
- OCR pipeline
- OCR confidence score
- Automatic retry path
- OCR statistics dashboard

### Expected Benefit
Potentially increases CV processing coverage from ~60-80% to 95%+.

---

## Priority 5: Better Extraction Confidence

### Goal
Increase recruiter trust.

### Deliverables
- Confidence scores per field
- Extraction metadata
- Validation indicators
- Manual review flags

### Example
```json
{
  "email": {
    "value": "candidate@example.com",
    "confidence": 0.99
  }
}
```

---

## Priority 6: Duplicate Candidate Detection

### Goal
Avoid duplicate profiles.

### Matching Inputs
- Email
- Phone
- Full name
- Experience history

### Suggested Libraries
- RapidFuzz
- TheFuzz

---

# Phase 3 (2-4 Months) - Recruiter Productivity

## Priority 7: Advanced Search

### Goal
Help recruiters find candidates faster.

### Deliverables
- Multi-skill searching
- Boolean filters
- Experience filtering
- Language filtering
- Education filtering

### Future Upgrade
- Elasticsearch
- OpenSearch

---

## Priority 8: Recruiter Dashboard

### Deliverables
- Total candidates
- Processing success rate
- Failed documents
- Top skills
- Top languages
- Daily activity trends

### Business Impact
High

---

## Priority 9: Candidate Timeline View

### Deliverables
- Career timeline
- Employment gap detection
- Experience summaries
- Company progression visualization

---

## Priority 10: Bulk Uploads

### Deliverables
- Multi-file upload
- ZIP upload
- Queue monitoring
- Bulk status tracking

---

# Phase 4 (4-6 Months) - AI-Powered Recruitment

## Priority 11: Job Matching Engine

### Goal
Rank candidates against job descriptions.

### Deliverables
- Candidate scoring
- Semantic matching
- Skill similarity
- Ranking explanations

### Suggested Stack
- Qdrant
- pgvector
- Weaviate
- OpenAI embeddings
- BGE embeddings

### Example Output
```text
Candidate A: 93%
Candidate B: 87%
Candidate C: 81%
```

---

## Priority 12: AI Recruiter Assistant

### Goal
Natural language candidate search.

### Example
```text
Show me senior Python developers
with Azure experience who speak French.
```

The assistant converts requests into structured searches.

---

## Priority 13: Skills Intelligence

### Deliverables
- Skill normalization
- Skill categorization
- Skill proficiency estimation
- Skill trend analytics

---

# Phase 5 (6+ Months) - Scale & Enterprise Readiness

## Priority 14: Observability

### Deliverables
- OpenTelemetry
- Prometheus
- Grafana
- Sentry
- Processing metrics

### KPIs
- Extraction accuracy
- OCR success rate
- Processing latency
- LLM failure rate

---

## Priority 15: Storage Modernization

### Goal
Prepare for large-scale document storage.

### Migration Path
- Azure Blob Storage
- AWS S3
- MinIO

Store file references in MongoDB instead of file contents.

---

## Priority 16: Queue Infrastructure

### When to Implement
After reaching meaningful document volume.

### Candidates
- RabbitMQ
- Kafka
- Redis Streams
- Azure Service Bus

---

# Recommended Delivery Order

| Priority | Initiative | Effort | Value |
|----------|------------|---------|--------|
| 1 | Authentication & RBAC | Medium | Very High |
| 2 | GDPR & Compliance | Medium | Very High |
| 3 | CI/CD | Low | Very High |
| 4 | OCR Support | Medium | Very High |
| 5 | Confidence Scoring | Low | High |
| 6 | Duplicate Detection | Medium | High |
| 7 | Advanced Search | Medium | High |
| 8 | Dashboard | Medium | High |
| 9 | Candidate Timeline | Medium | Medium |
| 10 | Bulk Upload | Low | Medium |
| 11 | Job Matching Engine | High | Very High |
| 12 | AI Recruiter Assistant | High | Very High |
| 13 | Skills Intelligence | Medium | High |
| 14 | Observability | Medium | Medium |
| 15 | Storage Modernization | Medium | Medium |
| 16 | Queue Infrastructure | High | Medium |

---

# Recommended Next Sprint

Focus exclusively on:

1. Authentication & RBAC
2. GDPR controls
3. GitHub Actions CI/CD
4. OCR Proof of Concept using PaddleOCR

These four initiatives provide the highest risk reduction and business value for the least implementation effort.
