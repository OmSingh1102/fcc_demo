---
title: Signs of a fake or altered ID
kind: fraud
countries: *
used_by: reader, checks
reader_note: check digits that fail, printed details unlike the MRZ, a number not in its type's format, an issue-to-expiry span the type never has, fonts or spacing that change within a field, a photo with hard edges or another resolution, a photo of a screen (moiré, pixels, a display's glare), SPECIMEN or SAMPLE text or a published sample's holder, and the backgrounds generated fakes reuse (the same carpet, bedsheet or desk).
fraud_findings: mrz_digits, mrz_differs, context, ai_review, altered, image_signs, didit
---
## The document itself
- MRZ check digits that do not add up; printed fields that differ from the MRZ.
- A number not in the format its type uses (see each document's entry); a check digit that fails (Aadhaar).
- Dates that cannot be: issued before the holder was born, an issue-to-expiry span the type never has, an issue date before the design existed.
- Fonts, sizes or spacing that change within one field; text that sits off the security background's lines.
- A photo with hard edges, another resolution or lighting than the card, or a face whose age does not fit the date of birth.

## The capture
- A photo of a screen: moiré bands, visible pixels, a display's glare or edge.
- A perfect, flat image with no wear and no reflection, where a phone photo of a real card shows some.
- The same background in several applications: generated fakes are often shown on carpets, bedsheets or desks the generator reuses.

## Known samples
- SPECIMEN, SAMPLE or "not a real document" printed on it; a holder named SAMPLE, SAMPLECARD, SPECIMEN or ERIKA MUSTERMANN (Germany's specimen name); a number from a government's published sample.

## Across applications
- One document number with different names or faces; one face with different names.

## What counts as fraud when an ID is rejected
- fraud_findings above: an ID rejected for any of these is rejected as fraud. The customer is told only that their identity could not be verified, never what gave it away (What customers are told: Rejected, without the reason).
- Any other rejection (expired, under the age limit) tells the customer the reason, so an honest customer can apply again with a valid document.
- Source: the console's rule before it was an entry, written for the demo; not yet reviewed by compliance.
