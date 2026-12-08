from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import service
from app import busy_cut_service as 忙切

api = APIRouter(prefix="/api")


class 开迁体(BaseModel):
    机号: str = "机甲"
    源宿: str = "宿甲"
    对端宿: str = "宿乙"


class 程号体(BaseModel):
    程号: str | None = None


class 忙点体(BaseModel):
    机号: str = "机甲"
    探针码: str | None = None
    世代: int | None = None
    忙态: str = "忙"


class 忙切体(BaseModel):
    机号: str = "机甲"
    程号: str | None = None
    窗号: str | None = None
    强切: bool = False


class 证号体(BaseModel):
    拒切证号: str


class 对撞体(BaseModel):
    机号: str = "机甲"
    轮数: int = 5
    交错半写: bool = True


@api.get("/健康")
def 健康():
    return {"ok": True, "名": "活迁"}


@api.get("/总览")
def 总览():
    return service.总览()


@api.get("/迁成核")
def 迁成核():
    return service.迁成核()


@api.post("/迁面卸净")
def 迁面卸净():
    return service.迁面卸净()


@api.post("/纳入客机")
def 纳入客机():
    return service.纳入客机()


@api.post("/开迁程")
def 开迁程(body: 开迁体):
    return service.开迁程(body.机号, body.源宿, body.对端宿)


@api.post("/追赶一轮")
def 追赶一轮(body: 程号体 = 程号体()):
    return service.追赶一轮(body.程号)


@api.post("/开窗切轨")
def 开窗切轨(body: 程号体 = 程号体()):
    return service.开窗切轨(body.程号)


@api.post("/对端认领起卷")
def 对端认领起卷(body: 程号体 = 程号体()):
    return service.对端认领起卷(body.程号)


@api.post("/零一主链")
def 零一主链():
    return service.零一主链()


# ---------------------------------------------------------------------------
# feature 12 · 忙点停机拒切（busy-cut-ban）
# 五面同框：切轨窗 / 客机档 / 认领席 / 迁程眉 / 迁成核
# ---------------------------------------------------------------------------

@api.get("/忙切/态")
def 忙切态():
    return 忙切.忙切快照()


@api.post("/忙切/重置")
def 忙切重置():
    return 忙切.重置忙切()


@api.post("/忙切/播种忙点")
def 忙切播种(body: 忙点体):
    return 忙切.播种忙点(body.机号, body.探针码, body.世代, body.忙态)


@api.post("/忙切/播种场景")
def 忙切播种场景():
    return 忙切.播种默认场景()


@api.post("/忙切/按切")
def 忙切按切(body: 忙切体):
    return 忙切.按切(body.机号, body.程号, body.窗号, body.强切)


@api.post("/忙切/松忙")
def 忙切松忙(body: 忙切体):
    return 忙切.松忙(body.机号)


@api.post("/忙切/开证")
def 忙切开证(body: 证号体):
    return 忙切.打开拒证(body.拒切证号)


@api.post("/忙切/留半写")
def 忙切留半写(body: 忙切体):
    return 忙切.留半写(body.机号)


@api.post("/忙切/抽证")
def 忙切抽证(body: 证号体):
    return 忙切.抽证(body.拒切证号)


@api.post("/忙切/清半写")
def 忙切清半写():
    return 忙切.清半写()


@api.post("/忙切/双窗对撞")
def 忙切双窗对撞(body: 对撞体):
    return 忙切.双窗对撞(body.机号, body.轮数, body.交错半写)
