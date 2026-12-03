---
title: Vietnamese passport
kind: document
countries: VNM
document: Passport
used_by: reader, decision, checks
date_order: day first
reader_note: the name prints family name first with diacritics (NGUYỄN VĂN AN) and without them in the MRZ; the holder's 12-digit personal identification number is printed on the data page; dates DD/MM/YYYY; runs 10 years for holders 14 and over and 5 years under 14.
fields: Full name, Document number, Nationality, Date of birth, Place of birth, Sex, Personal / national number, Date of issue, Date of expiry, Issuing authority
valid_years: 5, 10
rejects_on: expired, mrz_differs, image_signs
photo_tips: the photo page, laid flat, with the two lines of letters and <<< along the bottom fully in the picture
---
Source: Vietnam's Immigration Department (Ministry of Public Security); ICAO Doc 9303 Parts 3 and 4 for its MRZ. Written for the demo from public knowledge; its facts were checked on 3 December 2026 (see CONTEXT_CHECKS.md). Not yet reviewed by compliance.

## How to recognise it
- Code VNM; data page in Vietnamese and English; issued by the Immigration Department.

## What it prints
- Full name family-name first, with diacritics; date and place of birth (a province); sex; the 12-digit personal identification number (the chip ID card's); dates of issue and expiry.

## Rules
- 14 and over: 10 years, not extendable; under 14: 5 years.
- Every diacritic is dropped in the MRZ and Đ becomes D: NGUYỄN in print and NGUYEN in the MRZ is one name.
- Women keep their own family name at marriage: a married woman's passport carries her birth name.
- The personal identification number should be the one on the holder's chip ID card (see that entry).

## Signs of a fake
- A family-name-last order on the data page; a 12-digit number whose 4th to 6th digits do not fit the holder's sex and birth year.
