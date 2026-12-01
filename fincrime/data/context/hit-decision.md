---
title: Deciding a watchlist hit
kind: rules
countries: *
used_by: decision, checks
strong_reasons: name, gender, date_of_birth, deceased, photo, country_not_listed
weak_reasons: name_partial, place_of_birth, incarcerated, location, occupation, incorporation_year, industry
weak_needed: 2
year_gap_min: 3
needs_source: deceased, incarcerated, occupation, photo
person_only: photo
legal_forms: llc, l.l.c., ltd, limited, inc, incorporated, corp, corporation, co, company, plc, llp, lp, gmbh, ag, sa, sas, sarl, bv, nv, pte, pty, ooo, oao, zao, pao, jsc, ojsc, bhd, srl, spa
name_particles: al, el, bin, ibn, bint, binti, abu, um, umm, de, del
inconclusive_min_hits: 10
inconclusive_countries: PAK, VNM, IND
inconclusive_unless_id_from: USA
inconclusive_by: EDD
hit_risk_cleared: Low
hit_risk_high: true_match, sanctions
hit_risk_other: Medium
---
How the analysts decide each watchlist hit: is the customer the listed person, or not? The header lines decide; the words below explain them. The AI deciding a hit is given this entry and answers in its terms, and code holds the answer to it: a hit is cleared only on one strong reason, or on two weak ones.

Source: the client's screening and sanctions guidance (seen November 2026), in our words. Written for the demo; not yet reviewed by the client's compliance team.

## One strong reason, or two weak ones
- A strong reason clears a hit by itself (strong_reasons): the customer's name has a name the listed name does not; a different gender; a different date of birth, or a year of birth far enough from the listed one; the listed person has died; a photo from a reliable source shows someone else; a sanctions record about a country that is neither sanctioned nor prohibited (Sanctioned and prohibited places).
- A weak reason clears a hit only with another (weak_reasons, weak_needed): a partial name match; a different place of birth; the listed person is in prison; a different location; a different occupation; for a company, a different year of incorporation or industry.
- Nothing differs, or only one weak reason: the hit is a potential true match and goes to L2.
- Each listed party on an alert is decided on its own, with its own reasons.

## The name
Compare the customer's name, as the verified ID prints it, with the listed name and its aliases. One of three verdicts:
- Different: the customer's name has a name the listed name does not, another one or an extra one (Omar Faruk Siddiqui against a listed Omar Siddiqui; Leila Haddad against Rania Haddad). A strong reason.
- Can't conclude: every name of the customer's is in the listed name, in any order, spelling or transliteration (Mohammed, Mohd, Muhammad; Yusuf, Yousef), with a particle or without (Al, Bin, Bint, Abu, Um), joined or apart (Jianhua, Jian Hua). The name is then no reason at all.
- Partial: some names match and some only resemble each other (Hamid Edrisi against Hamid Rahman Idrisi). A weak reason.
- The customer's name shorter than the listed one (Daniel Moreno against Daniel Ivan Moreno): can't conclude, since the ID may leave a middle name out. Unless another reason settles the hit, ask the customer for their middle name, or for an ID that shows more of their name.
- For a company the legal form is not a name: LLC is the Russian OOO, and Ltd, GmbH and SA are forms too. A company name shorter than the listed one and inside it (Birch Ltd against Birch Garden Supplies LLC) is a partial match: a weak reason.

## Dates of birth
- A full listed date that differs from the customer's: strong. The same date with the day and the month exchanged is not a different date until both are known to be written the same way.
- A listed year, or a range of years: only when the customer's year is year_gap_min (3) or more years from it. 1987 against a listed 1989 does not count; 1990 against 1984–1986 does. The same year never counts.
- No listed date, or no date on the ID: no reason.

## Reasons that need more
- needs_source: the listed person's death, prison sentence and occupation count only with their source named (the record's own report, or an open source and its date).
- A prison sentence counts only when it makes it reasonable that the person is still inside (sentenced in 2018 to 25 years); a sentence short enough for an early release does not.
- A location, an occupation or a prison stay counts only when the two facts clash in time (the customer in Texas from 2012 to 2022, the listed person in Florida from 2016 to 2021).
- person_only: a photo is compared by a person, never by the AI.

## Closing a hit
- Approved: one strong reason, or two weak ones: the hit is low risk.
- Escalated: anything else goes to L2, as high risk or medium risk.
- The risk: a cleared hit is hit_risk_cleared (Low). An escalated hit is High when its outcome or its kind of record is one of hit_risk_high (a likely true match, a sanctions record), else hit_risk_other (Medium). hit_risk_high may also name escalate, request_documents, pep or adverse_media; the kinds of record are the risk methodology's category words. The client's decision matrix sets the risk; these three lines stand in until it is seen, and are where it goes.

## Rejected as inconclusive
- An alert with inconclusive_min_hits (10) or more hits from a country whose records give nothing more to tell people apart (inconclusive_countries: Pakistan, Vietnam, India), on a customer with no ID from the country that would settle it (inconclusive_unless_id_from: a US driving licence or passport), may be closed as a potential match and the application rejected as inconclusive.
- Only the levels in inconclusive_by (the EDD investigators) may do it, after searching for more identifiers and finding none. The client limits it to one product's applications; the console does not know the product, so it offers it on every application that qualifies.
- The hits are counted on every record the search found, not only those kept for the case.

## Sentences
The words the analyst writes on a hit, one a reason, then how it ends. The console fills in the words in braces; the QC lead puts the client's own wording here.
- name: Full name mismatch – the name on the customer's verified ID, {customer}, differs from the listed name, {listed}.
- name_partial: Partial name match – the name on the customer's verified ID, {customer}, is not a full match to the listed name, {listed}.
- gender: Gender mismatch – the customer is {customer}; the listed person is {listed}.
- date_of_birth: Date of birth mismatch – the customer was born {customer}; the listed date of birth is {listed}.
- deceased: Deceased – according to {source}, the listed person died {listed}.
- photo: Photo mismatch – the customer's ID photo is not the listed person's photo ({source}).
- country_not_listed: Risk irrelevant – the hit concerns {listed}, which is not a sanctioned or prohibited place; with no other suspicious activity on the account, it is risk irrelevant.
- place_of_birth: Place of birth mismatch – the customer was born in {customer}; the listed person in {listed}.
- incarcerated: In prison – according to {source}, the listed person {listed}.
- location: Location mismatch – the customer is located in {customer}; the listed person in {listed}.
- occupation: Occupation mismatch – according to {source}, the listed person {listed}; the customer {customer}.
- incorporation_year: Year of incorporation mismatch – the customer's company was incorporated in {customer}; the listed one in {listed}.
- industry: Industry mismatch – the customer's company {customer}; the listed one {listed}.
- approved: Under {rules}, this alert is low risk: approved.
- escalated: Under {rules}, this alert is {risk} risk: escalated for L2 review.
- ask_full_name: The customer's name, {customer}, is shorter than the listed name, {listed}: ask the customer for their middle name, or for an ID that shows more of their name.
- requested: Ask the customer for {request}.
- inconclusive: With no further identifiers to decide this alert, it is closed as a potential match, and the application is rejected as inconclusive ({rules}).
