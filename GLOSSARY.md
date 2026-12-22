# BuildGuard

BuildGuard helps game QA testers record verification results and decide whether a build qualifies for QA sign-off.

## Language

**Project**:
A game whose **Builds** are tracked together. Swordster is the first project.

**Build**:
A specific packaged version of a **Project** prepared for testing. A corrected executable is a different **Build**.

**Checklist**:
The set of checks assigned to a **Build** for verification, including which checks are required.

**Attempt**:
One recorded outcome of a **Checklist** check on a specific **Build**.

**Readiness**:
The assessment of a **Build** against its **Checklist**, taking current results and applicable **Defects** into account.

**QA sign-off**:
A tester’s approval of a **Build** against its **Checklist** at a particular point in its verification history. The production release decision remains separate.
_Avoid_: Release authorization, deployment approval

**Retest**:
A repeat of a check on the same **Build**.

**Fix verification**:
A check on a later **Build** to determine whether a previously observed failure has been resolved.

**Regression testing**:
Testing a changed **Build** for unintended effects on previously working behaviour.

**Artifact fingerprint**:
A value identifying the contents of a **Build**’s exported game files.

**Defect**:
A reported problem tracked within a **Project** from its originating **Build** through subsequent observations and **Fix verification**.

**Carried defect**:
An unresolved **Defect** that applies to a later **Build** on the same platform and configuration until its **Fix verification** there. A carried Critical defect blocks **QA sign-off**.

**Severity**:
The impact of a **Defect** on the game or its players.

**Priority**:
The urgency of addressing a **Defect**.

**Correction**:
An amendment to a recorded **Attempt** that fixes a recording mistake without implying another test was performed.

**Revocation**:
A tester’s explicit withdrawal of a **QA sign-off**.

**Ready for Verification**:
A **Defect** status indicating that a claimed fix is available for QA to test.

**Verified**:
A **Defect** status indicating that QA confirmed the fix on a specific **Build**.

**Closed**:
A **Defect** status indicating that investigation and verification are complete.

**Disposition**:
A documented explanation of how a **Defect** report was assessed, such as Duplicate or Cannot Reproduce.
