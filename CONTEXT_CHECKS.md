# Context entries: the source check of 3 December 2026

The context entries (`fincrime/data/context/*.md`) were written for the demo
from public knowledge. On 3 December 2026 the facts in 57 of the 70 entries
were checked against the issuing authority or standard where its pages could
be read, and against the nearest public source where they could not. This file
records what was checked, against what, what was corrected, and what still
could not be confirmed. **None of the entries has been reviewed by compliance
yet**: this check finds factual slips. It does not replace that review.

Each checked entry's Source line now says so and points here. The AI never
sees Source lines (`context.for_ai` strips them).

## How the check was done

- **Official sources first:** the issuing office's own pages (polisen.se,
  passportindia.gov.in, passports.gov.au, travel.state.gov, canada.ca,
  bmi.bund.de, service-public.gouv.fr, gov.uk, uidai.gov.in,
  incometax.gov.in, uscis.gov, boe.es, the Vietnamese government's news site),
  and for postcodes the Universal Postal Union's addressing page for each
  country (240 pages, `upu.int/.../addressingUnit/{iso3}En.pdf`).
- **Where no authority speaks (naming customs), or its site refused automated
  reading:** encyclopaedias, government country profiles, court rulings and
  news reports. Each such case is marked **secondary** below.
- **Three sources could not be read.** They returned "403 forbidden" to
  automated requests, and that was not worked around:
  - ICAO Doc 9303 (icao.int);
  - the EU Council's register of genuine documents (PRADO);
  - the UK government's 2006 *Guide to Names and Naming Practices*.

  What those would have settled is listed under
  [Not confirmed](#not-confirmed).
- **The UPU pages are dated:** most are 2005–2025. A postcode format a country
  changed after its page was written would not show up here.

## Corrections made (26)

| # | Entry | Was | Now | Source |
|---|---|---|---|---|
| 1 | passport-swe, passport-icao | Swedish passports run 5 years at any age | 5 years from age 12, **3 years under 12** (since August 2021); `valid_years: 3, 5` | [polisen.se: children's passports](https://polisen.se/tjanster-tillstand/pass-och-nationellt-id-kort/barn-och-ungdomar-pass/) |
| 2 | passport-ind | Minors: 5 years or until 18 | Same, but from 15 a minor may choose 10 years | [Passport Seva FAQ](https://services1.passportindia.gov.in/psp/FaqServicesAvailable) |
| 3 | passport-aus | Adults 10 years | Adults 10 years, or 5 years from 75 on request, or after two passports lost or stolen within 5 years | [passports.gov.au: adult passport](https://www.passports.gov.au/adult-passport), [lost and stolen](https://www.passports.gov.au/help/lost-and-stolen-passports) |
| 4 | passport-usa | "The expiry is usually the day before the 5th or 10th anniversary" | Removed: no source found; validity is "valid 10 years / 5 years" | [travel.state.gov](https://travel.state.gov/en/passports/apply/child/under-16.html), [22 U.S.C. 217a](https://www.govinfo.gov/link/uscode/22/217a) |
| 5 | national-id-vnm | Card runs to the 25th, 40th or 60th birthday | Also the **14th**, added by the Law on Identification from 1 July 2024; an older card runs to the date it prints | [Vietnamese identity card (secondary)](https://en.wikipedia.org/wiki/Vietnamese_identity_card) |
| 6 | national-id-vnm | The number "is their tax and social insurance number" | Tax number since 1 July 2025; social insurance number since 1 August 2025 | [Gov't news: tax code](https://en.baochinhphu.vn/id-numbers-to-be-used-as-personal-tax-code-from-july-2025-111241230102120542.htm), [Circular 86/2024](https://thuvienphapluat.vn/van-ban/EN/Thue-Phi-Le-Phi/Circular-86-2024-TT-BTC-taxpayer-registration/648715/tieng-anh.aspx), [Gov't news: social insurance](https://en.baochinhphu.vn/citizen-identification-cards-replace-social-insurance-codes-from-august-1-11125080616115797.htm) |
| 7 | national-id-any | Spain's DNI never expires from 70 | It did, until Royal Decree 255/2025 gave new ones an expiry date; those already issued are still in use | [BOE: Real Decreto 255/2025](https://www.boe.es/eli/es/rd/2025/04/01/255) |
| 8 | pan-ind | An unlinked PAN is inoperative | Unless the holder is exempt (non-resident, foreign citizen, 80 or over, resident of Assam, Jammu and Kashmir or Meghalaya) | [incometax.gov.in: link Aadhaar FAQ](https://www.incometax.gov.in/iec/foportal/help/e-filing-link-aadhaar-faq) |
| 9 | drivers-licence-gbr | No paper counterpart since June 2015 | Since 8 June 2015, **for a licence from Great Britain** (Northern Ireland runs its own) | [gov.uk: driving licence changes](https://www.gov.uk/government/news/driving-licence-changes) |
| 10 | residence-permit-any | Green card MRZ starts C1USA | C1USA, or C2USA for a commuter living in Canada or Mexico | [WA DSHS: reading a Permanent Resident Card](https://www.dshs.wa.gov/sites/default/files/ESA/eaz-manual/Reading%20a%20Permanent%20Resident%20Card.pdf) |
| 11 | names-turkish-persian | A married woman takes her husband's name | Usually has; since the Constitutional Court's 2023 ruling she may keep her own alone | [Constitutional Court of Türkiye](https://anayasa.gov.tr/en/news/constitutionality-review/press-release-concerning-the-decision-annulling-the-provision-entailing-the-married-woman-to-bear-her-husband-s-surname) |
| 12 | names-central-european | Lithuanian women: -ienė married, -aitė etc. unmarried | Also, since 2003, a plain -ė that does not show marital status (Kazlauskė) | [Lithuanian name (secondary)](https://en.wikipedia.org/wiki/Lithuanian_name) |
| 13 | names-central-european | Albanian documents print the father's name between the names | Removed: no source found | none |
| 14 | names-hispanic | Father's surname first, mother's second | By custom; Spain has let parents choose the order since 1999 | [Spanish naming customs (secondary)](https://en.wikipedia.org/wiki/Spanish_naming_customs) |
| 15 | names-hispanic | Portuguese and Brazilian names put the mother's surname first | *Usually* put it first | same |
| 16 | names-pakistani | A married woman's CNIC prints her husband's name | Her choice since 2021: father's or husband's name | [Dawn, 2021 (secondary)](https://www.dawn.com/news/1652563/women-now-free-to-retain-fathers-name-on-cnic-after-marriage-nadra-chairperson) |
| 17 | names-southeast-asian | A Filipina's maiden surname becomes her middle name | Usually does on her passport; some records keep her birth middle name | [DFA: names format under Philippine law](https://bernepe.dfa.gov.ph/images/Info_Sheet_on_Names_Format_under_Philippine_laws.pdf) |
| 18 | names-southeast-asian | Many Indonesians have one name | Same; since 2022 a newborn must be given at least two words | [Coconuts Jakarta, 2022 (secondary)](https://coconuts.co/jakarta/news/new-regulations-say-indonesians-must-have-at-least-2-names-and-they-cant-be-weird) |
| 19 | names-south-asian | A record may add the house and island after a Maldivian name | An official ID may print the house name **before** the given names | [Unique house names in Maldives (secondary)](https://en.wikipedia.org/wiki/Unique_house_names_in_Maldives) |
| 20 | names-pacific | In Tonga and Kiribati the father's given name is the surname | Tonga and Kiribati removed; Tonga's surnames are inherited, often both parents' | [SBS Cultural Atlas: Tongan naming (secondary)](https://culturalatlas.sbs.com.au/tongan-culture/tongan-culture-naming) |
| 21 | names-central-asian | Georgian endings -shvili, -dze, -ia, -ava, -uri | Mostly -shvili, -dze, -ia, -ua, -ava, -ani or -iani, -eli, -uri or -uli | [Georgian name (secondary)](https://en.wikipedia.org/wiki/Georgian_name) |
| 22 | company-any | EU beneficial owner: more than 25% | Same today; from 10 July 2027 the AML Regulation (EU) 2024/1624 sets 25% or more | [Directive 2015/849 art. 3](https://www.legislation.gov.uk/eudr/2015/849/article/3/data.html) |
| 23 | addresses-islands | Most Caribbean and Pacific places have no postcodes | Many do (Anguilla, Saint Kitts and Nevis, Saint Lucia, Saint Vincent, Montserrat, Haiti, Guyana, Turks and Caicos, Pitcairn); Jamaica has none, Kingston only numbered districts; Aruba, Curaçao, Sint Maarten, the BES islands, Suriname and the Cook Islands have none | UPU country pages (below) |
| 24 | addresses-islands | The Cook Islands, Niue and Tokelau have no postcodes | Niue has 4 digits; Samoa WS + 4 digits; Tuvalu 6 digits; Kiribati and Nauru short codes of letters and digits; Tokelau follows New Zealand; the Cook Islands none | UPU country pages |
| 25 | addresses-europe-more | Serbia: 5 digits | Also a 6-digit address code, PAK | [UPU: Serbia](https://www.upu.int/UPU/media/upu/PostalEntitiesFiles/addressingUnit/srbEn.pdf) |
| 26 | addresses-cis | Kazakhstan: 6 digits | Two systems: the old 6 digits and, since about 2016, a 7-character code (D03K5Y2); either may appear | [UPU: Kazakhstan](https://www.upu.int/UPU/media/upu/PostalEntitiesFiles/addressingUnit/kazEn.pdf) (committed earlier as `10ffe75`) |

## What was checked and found right

### Passports

- **passport-icao:**
  - TD3 is 2 lines of 44 characters; TD1 is 3 lines of 30.
  - Check digits are weighted 7-3-1.
  - Children's passports usually run 5 years, adults' 10.
  - **Secondary only:** search copies of [Doc 9303 Part 3](https://icao.int/publications/Documents/9303_p3_cons_en.pdf); the document itself could not be read.
- **passport-gbr:** adults 10 years, with no extra months carried over since September 2018; children 5 years. Source: [gov.uk caseworker guidance](https://www.gov.uk/government/publications/historic-passport-information-caseworker-guidance/historic-passport-information-accessible).
- **passport-usa:**
  - 10 years from 16, 5 years under 16.
  - Next Generation passports have a number that starts with a letter.
  - Source: [travel.state.gov](https://travel.state.gov/content/travel/en/passports/passport-help/next-generation-passport.html).
- **passport-can:** 5 or 10 years for adults; 5 years for children; the X marker. Source: [canada.ca](https://www.canada.ca/en/immigration-refugees-citizenship/services/canadian-passports/change-sex.html).
- **passport-deu:** 10 years from 24, 6 years under 24. Source: [bmi.bund.de](https://www.bmi.bund.de/SharedDocs/faqs/DE/themen/moderne-verwaltung/reisepass/beantragung-kosten-abholung/gueltigkeitsdauer-liste.html).
- **passport-fra:** 10 years for adults, 5 for minors. Source: [service-public.gouv.fr](https://www.service-public.gouv.fr/particuliers/vosdroits/F14930?lang=en).
- **passport-vnm:**
  - 10 years from 14, 5 years under 14, not extendable.
  - **Secondary:** [LawNet](https://lawnet.vn/thong-tin-phap-luat/en/chinh-sach-moi/what-to-know-about-regular-passports-163838.html) and [Thư viện Pháp luật](https://thuvienphapluat.vn/archive/Nghi-dinh-136-2007-ND-CP-xuat-canh-canh-cua-cong-dan-Viet-Nam-vb54797.aspx).
- **passport-swe, passport-ind, passport-aus:** the rest of each entry agreed with the sources in the table.

### National IDs, Aadhaar, PAN, licences, permits

- **national-id-fra:**
  - A card issued to an adult from 2004 to 2013 is valid 15 years though it prints 10.
  - Source: [ANTS](https://passeport.ants.gouv.fr/aide-et-contact/carte-nationale-d-identite).
- **national-id-deu:**
  - The 6-digit card access number (CAN) on the front.
  - The 9-character number without vowels.
  - **Secondary only:** search excerpts of PRADO and [personalausweisportal.de](https://www.personalausweisportal.de/Webs/PA/DE/buergerinnen-und-buerger/der-personalausweis/gebuehren-und-gueltigkeit/gebuehren-und-gueltigkeit-node.html), because PRADO refused automated reading.
- **aadhaar-ind:**
  - 12 digits with a Verhoeff check digit.
  - Masked Aadhaar shows only the last 4.
  - The Virtual ID has 16 digits.
  - Aadhaar is proof of identity, not of citizenship or date of birth.
  - Source: [UIDAI](https://uidai.gov.in/en/your-aadhaar) and its [handbook](https://uidai.gov.in/images/AadhaarHandbook2021.pdf).
- **pan-ind:**
  - The 4th character gives the holder type (P a person, C a company, …).
  - The 5th character is the surname's first letter.
  - Inoperative since 1 July 2023 if not linked.
  - Source: [incometax.gov.in](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/link-aadhaar) and its [press release](https://www.incometax.gov.in/iec/foportal/sites/default/files/2023-03/Refer%20Press%20Release.pdf).
- **drivers-licence-gbr:**
  - Renewal every 3 years from 70; the photocard is renewed every 10 years.
  - Source: [gov.uk](https://www.gov.uk/renew-driving-licence-at-70).
  - The driver number's date-of-birth digits (decade, month + 50 for a woman, day, year) are the only part the console checks (`dvla_ok`). **Secondary only:** DVLA does not publish the layout.
- **drivers-licence-usa:**
  - The REAL ID star.
  - REAL ID enforced from 7 May 2025.
  - Vertical cards for under-21s.
  - Sources: [TSA](https://www.tsa.gov/news/press/releases/2022/12/06/new-york-residents-reminded-get-their-real-id-board-airplane) and [AAMVA's card design standard](https://aamva.org/DL-ID-Card-Design-Standard).
- **drivers-licence-any, national-id-any:** general statements, consistent with the country sources above.
- **residence-permit-any:**
  - A green card runs 10 years.
  - A conditional green card runs 2 years.
  - Source: [USCIS](https://uscis.gov/forms/when-to-file-your-petition-to-remove-conditions).

### Addresses (17 entries)

- **Postcodes:**
  - Every postcode format the entries name was compared with that country's UPU page. All matched, apart from corrections 23–26.
  - Taiwan (3 + 3 digits since 2020) has no UPU page and was checked against a secondary source.
  - Hong Kong, Macao and the UAE have no postcodes: their UPU pages give addresses without one, Macao's says a system is being developed, and the UAE's says mail goes to P.O. Boxes only.
- **US addresses:** APO/FPO/DPO with AA, AE and AP; the ZIP codes used by Micronesia, the Marshall Islands and Palau. Source: [USPS Publication 28](https://pe.usps.com/text/pub28/28c2_010.htm).
- **Ireland:** Eircode, since July 2015. Source: [eircode.ie](https://www.eircode.ie/what-is-eircode).
- **Australian territories' postcodes:** Source: [Australia Post](https://auspost.com.au/postcode/cocos-island).
- **Renamed places:**
  - Gqeberha. Sources: [SA government news](https://www.sanews.gov.za/index.php/node/50807) and [UNGEGN](https://mdgs.un.org/unsd/ungegn/sessions/3rd_session_2023/documents/GEGN.2_2023_134_CRP134.pdf).
  - Huế becoming a centrally governed city on 1 January 2025. Source: [VTV](https://english.vtv.vn/news/resolution-recognising-hue-city-as-a-centrally-governed-municipality-announced-20250111022024344.htm).
  - The others (Dnipro, Kropyvnytskyi, Astana, Gurugram, Prayagraj, Odisha, Puducherry, Chattogram, Eswatini, Ciudad de México) are **secondary**: encyclopaedia entries.
- **Vietnam:**
  - Provinces merged from 63 to 34, and districts abolished, from 1 July 2025.
  - **Secondary:** [law firm](https://www.rajahtannasia.com/viewpoints/vietnams-new-era-of-governance-key-reforms-effective-1-july-2025/) and [business briefings](https://www.vietnam-briefing.com/news/vietnams-government-introduces-official-plan-for-provincial-mergers.html); the National Assembly resolution itself was not read.
- **Nepal:** Village Development Committees replaced in 2017. **Secondary**.
- **South Korea:** road-name addresses since 2014; 5-digit postcodes since 2015. Confirmed by UPU and secondary sources.

### Names (19 entries)

No standard governs naming customs, so these were checked against secondary sources:
- encyclopaedia entries;
- the UK Home Office's country profiles ([Mongolia](https://www.gov.uk/government/publications/mongolia-knowledge-base-profile/mongolia-knowledge-base-profile), [Italy](https://www.gov.uk/government/publications/italy-knowledge-base-profile/italy-knowledge-base-profile), [Indonesia](https://www.gov.uk/government/publications/indonesia-knowledge-base-profile/indonesia-knowledge-base-profile));
- the UK's toponymic factfiles ([Somalia](https://assets.publishing.service.gov.uk/media/6968c8ec5fd54abe6531a7a8/Somalia_Toponymic_Factfile.pdf), [Pacific Islands](https://assets.publishing.service.gov.uk/media/6aeb19bfe87b2eb305b3ef8f/Pacific_Islands_Toponymic_Factfile.pdf));
- the UN's romanisation papers ([Ukrainian](https://unstats.un.org/UNSD/geoinfo/UNGEGN/docs/10th-uncsgn-docs/econf/E_CONF.101_84_Roman_system_Ukraine_eng.pdf), [Korean](https://unstats.un.org/UNSD/geoinfo/UNGEGN/docs/8th-uncsgn-docs/inf/8th_UNCSGN_econf.94_INF.68.pdf));
- Greece's [passport transliteration tool](https://passport.gov.gr/passports/GrElotConverter/GrElotConverterEn.html);
- the [Library of Congress on Thai names](https://blogs.loc.gov/law/2025/07/understanding-thai-names-law-and-culture/).

Apart from corrections 11–21, these sources agreed with the entries.

### Companies

- **company-gbr:**
  - People with significant control are those with more than 25% of the shares or votes, or the right to appoint or remove most directors.
  - The register shows only the month and year of birth.
  - Source: [Companies House guidance](https://www.gov.uk/guidance/people-with-significant-control-pscs).
- **company-any:** the EU's 25% threshold (correction 22). The FATF guidance named in its Source line was not re-read.

## Not confirmed

These parts of the entries could not be confirmed from an official source. They were left as written unless a correction above says otherwise.

- **ICAO Doc 9303 itself:** the MRZ layout, the check-digit weights and the transliteration table (Ä → AE, Ø → OE, Þ → TH, Cyrillic Ю → IU, Я → IA) were confirmed only from secondary copies, because icao.int refused automated reading.
- **The German ID card's number format and CAN:** confirmed only from search excerpts, because PRADO refused automated reading.
- **The green card's MRZ beyond its first characters:** not confirmed.
- **Aadhaar's first digit (never 0 or 1):** found only in vendor and blog sources. UIDAI does not publish it.
- **The UK driver number beyond the date-of-birth digits** (initials, the arbitrary digit, the check characters): DVLA does not publish it, and the console does not check it.
- **The Vietnamese ID number's structure** (province code, the digit giving century and sex, the birth year): found only in secondary sources. Decree 137/2015 and Circular 07/2016 were not read.
- **Names:**
  - Cambodian name order (family name first).
  - Kiribati naming: no source found, so it was removed from the father's-name rule rather than guessed.
  - The romanisation Taiwanese passport holders choose.
- **Where sources disagree:** the Philippine married woman's middle name (the entry now says so).
- **The UK naming guide (2006):** could not be read; the names entries do not rely on it.

## Entries not checked (13)

These hold the client's rules (in our words), the console's own rules or the analysts' lessons. No public source can check them; the client's compliance team or the QC lead does.

| Entry | What it holds |
|---|---|
| accepted-documents | Stand-in until the client sends the documents it accepts |
| across-applications | The console's rule: one ID belongs to one person |
| closing-rules | The console's defaults |
| company-usa | The client's screening guidance, and US state business registers (the register list was not re-checked) |
| customer-messages | The console's wording |
| escalation-rules | The client's SOP |
| fraud-patterns | The team's own log |
| fraud-signs | The team's own notes |
| hit-decision | The client's screening guidance |
| lessons-screening | Analysts' corrections approved by the QC lead |
| proof-of-address | The client's SOP and a review meeting |
| risk-methodology | Common practice, until the client's methodology replaces it |
| sanctioned-places | The client's screening guidance |

## Saved versions in the database

An entry saved on the Context page overrides its file. One does: passport-swe.
- **Version 2** was saved by the QC lead from lesson L1. It still said `valid_years: 5` and "5 years for everyone", so a child's 3-year Swedish passport would have been flagged.
- **Version 3** was saved on 3 December 2026 at the developer's request, not by the QC lead. It is the checked file text with lesson L1 kept as it was. The context layer is now C3.
- Version 2 stays in the entry's history.
- A backup of the database from before the save is `fincrime_screening.db.backup-before-passport-swe-v3`. It is not in the repository.
