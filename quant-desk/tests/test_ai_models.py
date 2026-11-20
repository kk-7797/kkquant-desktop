"""quant_desk.ai.models 测试 —— 蒸馏相关的网络结构与损失函数。

依赖 torch（ai extra），缺失时整文件跳过。
"""
from __future__ import annotations

import pytest

torch = pytest.importorskip("torch")
import torch.nn.functional as F

from quant_desk.ai.features import N_FEATURES
from quant_desk.ai.models import TCNStudent, TransformerTeacher, distillation_loss


def test_teacher_forward_shape() -> None:
    m = TransformerTeacher(N_FEATURES)
    out = m(torch.randn(4, 30, N_FEATURES))
    assert out.shape == (4, 1)


def test_student_forward_shape() -> None:
    m = TCNStudent(N_FEATURES)
    out = m(torch.randn(4, 30, N_FEATURES))
    assert out.shape == (4, 1)


def test_student_has_fewer_params_than_teacher() -> None:
    t = sum(p.numel() for p in TransformerTeacher(N_FEATURES).parameters())
    s = sum(p.numel() for p in TCNStudent(N_FEATURES).parameters())
    assert s < t


def test_distillation_loss_is_nonneg_scalar() -> None:
    s = torch.randn(8, 1)
    t = torch.randn(8, 1)
    y = torch.randint(0, 2, (8,)).long()
    loss = distillation_loss(s, t, y, T=4.0, alpha=0.7)
    assert loss.dim() == 0
    assert float(loss) >= 0.0


def test_distillation_loss_alpha_one_equals_bce() -> None:
    logits = torch.randn(8, 1)
    y = torch.randint(0, 2, (8,)).long()
    loss = distillation_loss(logits, logits, y, T=4.0, alpha=1.0)
    bce = F.binary_cross_entropy_with_logits(logits, y.float().unsqueeze(1))
    assert abs(float(loss) - float(bce)) < 1e-5


def test_distillation_loss_zero_kd_when_identical_teacher() -> None:
    logits = torch.randn(8, 1)
    y = torch.randint(0, 2, (8,)).long()
    loss = distillation_loss(logits, logits, y, T=4.0, alpha=0.7)
    bce = F.binary_cross_entropy_with_logits(logits, y.float().unsqueeze(1))
    # 软标签 KL 在 teacher==student 时为 0，仅剩 alpha·BCE
    assert abs(float(loss) - 0.7 * float(bce)) < 1e-5
