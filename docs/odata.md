# Knesset OData — what we use and what we found

Checked on 2026-12-20 against `https://knesset.gov.il/Odata/ParliamentInfo.svc/$metadata`.

## Protocol
- **OData v3** (EDMX 1.0, JSON `odata=minimalmetadata`). Not v4.
- JSON via `Accept: application/json` or `$format=json`.
- Server paging: **100 rows per page**, next page in `odata.nextLink` (relative URL with `$skiptoken`).
- `$count` needs `Accept: text/plain` (JSON gives HTTP 415).
- Dates are naive strings in Israel local time (`2026-11-10T00:00:00`).

## Entity sets in ParliamentInfo.svc
KNS_Agenda, KNS_Bill*, KNS_CmtSessionItem, KNS_CmtSiteCode, KNS_Committee, KNS_CommitteeSession,
KNS_Document*, KNS_Faction, KNS_GovMinistry, KNS_IsraelLaw*, KNS_ItemType, KNS_JointCommittee,
KNS_KnessetDates, KNS_Law, KNS_LawBinding, KNS_MkSiteCode, KNS_Person, KNS_PersonToPosition,
KNS_PlenumSession, KNS_PlmSessionItem, KNS_Position, KNS_Query, KNS_Status.

**Plenum votes (`KNS_PlenumVote`, `KNS_PlenumVoteResult`) are not in this service.** They must live in a
separate service; to be located when we work on votes.

## Tables used by `load_members`
| Entity | Fields used | Notes |
|---|---|---|
| KNS_KnessetDates | KnessetNum, Name, PlenumStart, PlenumFinish, IsCurrent | One row per assembly; current = Knesset 26 (since 2026-11-10) |
| KNS_Faction | FactionID, Name, KnessetNum, StartDate, FinishDate, IsCurrent | No coalition flag. K26 has 12 factions incl. a split ("זהות", 2026-12-02) |
| KNS_PersonToPosition | PersonToPositionID, PersonID, PositionID, KnessetNum, FactionID, StartDate, FinishDate | All roles in one table, filtered by PositionID |
| KNS_Person | PersonID, FirstName, LastName, GenderID | GenderID 251 = male, 250 = female |
| KNS_MkSiteCode | KnsID (= PersonID), SiteId | SiteId = MK id on the Knesset website; likely the join key for presence data |

## Position ids (KNS_Position)
- 43 חבר הכנסת, 61 חברת הכנסת → `mk_term`
- 54 חבר/ת סיעה → `faction_membership` (FactionID is set only on these rows and on 48)
- 48 יו"ר סיעה → `faction_membership.is_faction_head`
- Others (39 שר, 57 שרה, 40/59 סגן/ית שר, 41/42 committee chair/member, 122 Speaker, 131 opposition head…) are not loaded yet.

## Knesset 26 snapshot (2026-12-20)
360 position rows; 131 people have served as MKs, 120 serve today. 11 have left (mostly 13–16 Dec,
consistent with ministers resigning under the "Norwegian law") and been replaced.

## Assumptions (unverified)
- End dates are treated as exclusive: a replacement MK starts on the same day the predecessor's row ends.
- `is_current` on an MK is derived from an open MK row in the current Knesset, not from `KNS_Person.IsCurrent`
  (which is also true for ministers who resigned their seat).
