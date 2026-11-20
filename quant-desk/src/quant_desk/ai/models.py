"""AI 模型定义（训练侧，依赖 torch；app 运行时与推理不导入本模块）。

- Teacher：Transformer 编码器（捕捉长周期依赖），离线训练，算力充足。
- Student：TCN（膨胀因果卷积），轻量，蒸馏后导出 ONNX 做 CPU 实时推理。

两者 I/O 完全一致：输入 ``(B, window, N_FEATURES)``，输出 ``(B, 1)`` 的涨概率 logit
（经 sigmoid → prob_up）。这保证 ONNX 推理与训练契约对齐。
"""
from __future__ import annotations

import torch
import torch.nn as nn


class TransformerTeacher(nn.Module):
    """Transformer 编码器时序模型（Teacher）。"""

    def __init__(
        self,
        n_features: int,
        d_model: int = 64,
        nhead: int = 4,
        num_layers: int = 2,
        dim_feedforward: int = 128,
        dropout: float = 0.1,
        max_len: int = 500,
    ) -> None:
        super().__init__()
        self.input_proj = nn.Linear(n_features, d_model)
        self.pos = nn.Parameter(torch.zeros(1, max_len, d_model))
        encoder_layer = nn.TransformerEncoderLayer(
            d_model, nhead, dim_feedforward, dropout, batch_first=True
        )
        self.encoder = nn.TransformerEncoder(encoder_layer, num_layers)
        self.head = nn.Linear(d_model, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # (B, S, F)
        B, S, _ = x.shape
        x = self.input_proj(x) + self.pos[:, :S, :]
        h = self.encoder(x)  # (B, S, d)
        h = h.mean(dim=1)  # 时间维均值池化
        return self.head(h)


class TCNStudent(nn.Module):
    """膨胀因果卷积时序模型（Student），参数远少于 Teacher。"""

    def __init__(
        self,
        n_features: int,
        channels: int = 32,
        kernel_size: int = 3,
        num_layers: int = 4,
        dropout: float = 0.1,
    ) -> None:
        super().__init__()
        self.input_proj = nn.Conv1d(n_features, channels, 1)
        self.blocks = nn.ModuleList()
        for i in range(num_layers):
            dilation = 2 ** i
            pad = dilation * (kernel_size - 1)
            self.blocks.append(
                nn.Sequential(
                    nn.Conv1d(channels, channels, kernel_size, padding=pad, dilation=dilation),
                    nn.ReLU(),
                    nn.Dropout(dropout),
                )
            )
        self.head = nn.Linear(channels, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # (B, S, F)
        x = x.transpose(1, 2)  # (B, F, S)
        x = self.input_proj(x)  # (B, C, S)
        for block in self.blocks:
            x = block(x)
        x = x.mean(dim=2)  # 时间维全局均值池化
        return self.head(x)


def distillation_loss(
    student_logits: torch.Tensor,
    teacher_logits: torch.Tensor,
    labels: torch.Tensor,
    T: float = 4.0,
    alpha: float = 0.7,
) -> torch.Tensor:
    """知识蒸馏损失 = α·硬标签 BCE + (1-α)·温度软标签 KL。

    二分类单 logit 转成两类的 logits（[-l, l]）再做 softmax/KL。
    """
    labels_f = labels.float().unsqueeze(1)
    task_loss = nn.functional.binary_cross_entropy_with_logits(student_logits, labels_f)
    s = torch.cat([-student_logits, student_logits], dim=1) / T
    t = torch.cat([-teacher_logits, teacher_logits], dim=1) / T
    kd_loss = nn.functional.kl_div(
        nn.functional.log_softmax(s, dim=1),
        nn.functional.softmax(t, dim=1).detach(),
        reduction="batchmean",
    ) * (T * T)
    return alpha * task_loss + (1 - alpha) * kd_loss
