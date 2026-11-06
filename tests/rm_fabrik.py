"""Bygger syntetiska .rm-filer, så att inga riktiga anteckningar hamnar i repot."""
import io
from dataclasses import dataclass, field

from rmscene import (
    CrdtId,
    CrdtSequenceItem,
    LwwValue,
    SceneGroupItemBlock,
    SceneLineItemBlock,
    SceneTreeBlock,
    TreeNodeBlock,
    simple_text_document,
    write_blocks,
)
from rmscene import scene_items as si

ROT = CrdtId(0, 1)
INGEN = CrdtId(0, 0)
TID = CrdtId(0, 12)


def linje(x1, y1, x2, y2, verktyg=si.Pen.FINELINER_1, farg=si.PenColor.BLACK, bredd=16):
    steg = 40
    punkter = [si.Point(x1 + (x2 - x1) * i / steg, y1 + (y2 - y1) * i / steg, 0, 0, bredd, 100)
               for i in range(steg + 1)]
    return si.Line(color=farg, tool=verktyg, points=punkter, thickness_scale=2.0, starting_length=0.0)


@dataclass
class Lager:
    linjer: list = field(default_factory=list)
    raderade: int = 0
    synligt: bool = True
    ankare_x: float | None = None
    ankare_id: CrdtId | None = None


def rm_fil(*lager: Lager, text: str | None = None) -> bytes:
    if text is not None:
        tradblock = (TreeNodeBlock, SceneTreeBlock, SceneGroupItemBlock)
        block = [b for b in simple_text_document(text) if not isinstance(b, tradblock)]
    else:
        block = []
    block.append(TreeNodeBlock(si.Group(ROT)))
    for nr, l in enumerate(lager):
        lid = CrdtId(0, 11 + nr * 1000)
        ankare = {}
        if l.ankare_x is not None:
            ankare = {"anchor_id": LwwValue(TID, l.ankare_id or si.END_MARKER),
                      "anchor_type": LwwValue(TID, 1),
                      "anchor_threshold": LwwValue(TID, 0.0),
                      "anchor_origin_x": LwwValue(TID, l.ankare_x)}
        block.append(SceneTreeBlock(tree_id=lid, node_id=INGEN, is_update=True, parent_id=ROT))
        block.append(TreeNodeBlock(si.Group(lid, label=LwwValue(TID, "Lager"),
                                            visible=LwwValue(TID, l.synligt), **ankare)))
        block.append(SceneGroupItemBlock(parent_id=ROT, item=CrdtSequenceItem(
            CrdtId(0, 13 + nr), INGEN, INGEN, 0, lid)))
        vanster = INGEN
        poster = [(CrdtId(1, 100 + nr * 1000 + i), v, 0) for i, v in enumerate(l.linjer)]
        poster += [(CrdtId(1, 500 + nr * 1000 + i), None, 1) for i in range(l.raderade)]
        for post_id, varde, langd in poster:
            block.append(SceneLineItemBlock(parent_id=lid, item=CrdtSequenceItem(
                post_id, vanster, INGEN, langd, varde)))
            vanster = post_id
    buf = io.BytesIO()
    write_blocks(buf, block)
    return buf.getvalue()
