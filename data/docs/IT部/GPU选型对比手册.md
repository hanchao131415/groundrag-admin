# GPU 选型对比手册

## NVIDIA 数据中心 GPU 产品线

### H100 (Hopper 架构)
- 显存：80GB HBM3
- FP16 算力：2000 TFLOPS
- NVLink 带宽：900 GB/s
- TDP：700W
- 适用场景：大模型训练、科学计算

### H800 (Hopper 架构)
- 显存：80GB HBM3
- FP16 算力：1600 TFLOPS
- NVLink 带宽：400 GB/s
- 适用场景：国内合规的大模型训练

### A100 (Ampere 架构)
- 显存：80GB HBM2e
- FP16 算力：624 TFLOPS
- NVLink 带宽：600 GB/s

### GB200 (Blackwell 架构)
- 显存：192GB HBM3e
- FP16 算力：2500 TFLOPS
- NVLink 带宽：1800 GB/s
- 适用场景：超大规模模型训练、多模态 AI

## 选型建议
1. 预算充足且需要最强性能 → GB200
2. 大模型训练主力 → H100
3. 国内合规需求 → H800
4. 推理和中小规模训练 → A100
