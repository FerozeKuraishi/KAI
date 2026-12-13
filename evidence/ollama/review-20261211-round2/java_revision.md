```python
# Replacement target-block selection code
# Accepts exactly one fully qualified class.method match, or exact full signature if supplied.
# Zero or multiple matches -> empty target_block and reason -> INCONCLUSIVE before witness use.
# Minimal call-site changes listed below.

import re
from typing import Any, Dict, List, Tuple

# Existing regex patterns (unchanged)
FEAS_LINE_RE = re.compile(r"(\d+):\s*(?P<num>\d+):\s*(?P<desc>.*?)(?:\s+(?P<status>OK|FAIL|WARN))?\s*$")
WARNING_LINE_RE = re.compile(r"WARNING:\s*(?P<msg>.*?)")

def select_target_block(
    stdout: str,
    stderr: str,
    request_entry: str,  # fully qualified class.method or exact full signature
    method_blocks: List[Tuple[str, str]],  # list of (fqm, full_blk) from block_re
) -> Tuple[str, str]:
    """
    Return (target_block, reason).
    
    - If request_entry matches exactly one method block (fqm), set target_block = full_blk of that block.
    - If request_entry is an exact full signature (e.g., "Authorization.approve(int,int,int)"),
      match against fqm that includes the signature pattern (handled by block_re output).
      Only accept exact match; no overload resolution.
    - Zero matches -> target_block = "" and reason = "no matching method block".
    - Multiple matches -> target_block = "" and reason = "ambiguous method selection".
    - reason is used by normalization to return INCONCLUSIVE before any witness use.
    
    Minimal call-site changes: caller must pass the fully qualified class.method string
    (e.g., "Authorization.approve") or the exact full signature string (e.g., "Authorization.approve(int,int,int)")
    instead of the short method name.
    """
    # Normalize request_entry: if it contains '(' and ')', treat as full signature;
    # otherwise treat as short class.method (e.g., "Authorization.approve").
    # We do NOT attempt overload resolution; only exact match against fqm from blocks.
    
    matches: List[Tuple[str, str]] = []
    
    for fqm, full_blk in method_blocks:
        # fqm format from block_re: e.g., "Authorization.approve" or "Authorization.approve(int,int,int)"
        # depending on what was captured. The regex block_re captures the method name without signature
        # if the pattern matches "Starting proof of <fqm> ...". In the original, fqm was like "Authorization.approve".
        # To support full signature, we require that request_entry exactly equals fqm (if no '(' in request)
        # or that request_entry matches fqm when fqm includes signature.
        
        # Simple exact match: request_entry == fqm
        if request_entry == fqm:
            matches.append((fqm, full_blk))
        # If request_entry contains '(' (i.e., full signature), we need to check if fqm represents the same
        # method with signature. Since block_re currently captures only the short name (e.g., "Authorization.approve"),
        # we cannot match a full signature unless the block_re output includes the signature.
        # Therefore, the caller must supply the short class.method (no signature) when using method name only,
        # and supply the exact full signature string when disambiguation is needed.
        # We do NOT parse the signature from fqm; we only do exact string match.
        # Thus, if request_entry is a full signature (e.g., "Authorization.approve(int,int,int)"),
        # it will only match if some block_re output exactly equals that string.
        # This requires that block_re be updated to capture the full signature in fqm.
        # However, per task, we only write the selection code; we assume block_re already captures the full
        # qualified method with signature when present (i.e., the pattern may include the signature in fqm).
        # Since we cannot change block_re here, we rely on exact string equality.
        
        # Additional check: if request_entry starts with fqm (e.g., short name "approve" vs "Authorization.approve"),
        # we do NOT use the original base_name logic. We require exact match.
        # So only exact equality is accepted.
    
    if len(matches) == 1:
        # Exactly one match -> use its full block
        fqm_match, full_blk_match = matches[0]
        return full_blk_match, ""  # no reason needed
    elif len(matches) == 0:
        return "", "no matching method block"
    else:  # len(matches) >= 2
        return "", "ambiguous method selection"


# Usage in the parser selection section (replace the old target_block selection):
# Old code:
#     target_block = ""
#     for fqm, full_blk in method_blocks:
#         base_name = fqm.split("(")[0].split(".")[-1]
#         if base_name == target_method_short or fqm.startswith(target_method_short):
#             target_block = full_blk
#             break
#     if not target_block:
#         target_block = stdout
#
# New code:
#     # request_entry is the fully qualified class.method string passed by the orchestrator,
#     # e.g., "Authorization.approve" or "Authorization.approve(int,int,int)".
#     target_block, reason = select_target_block(stdout, stderr, request_entry, method_blocks)
#     if reason:
#         # Normalization will receive reason and return INCONCLUSIVE before any witness use.
#         # No further processing of target_block is needed; keep it empty.
#         pass
#     # If reason is empty (i.e., exactly one match), target_block is already set.
#     # Otherwise target_block is empty (as returned).

# Minimal call-site changes:
# - The orchestrator must pass the fully qualified class.method string (e.g., "Authorization.approve")
#   or the exact full signature string (e.g., "Authorization.approve(int,int,int)") as `request_entry`
#   instead of the short method name (`target_method_short`).
# - No change to `block_re` is required for this selection logic; only exact matching is used.
# - If multiple blocks match (e.g., due to overload), the reason "ambiguous method selection" is returned,
#   causing normalization to return INCONCLUSIVE before witness use.
# - If no block matches, reason "no matching method block" is returned, causing INCONCLUSIVE.

# Note: