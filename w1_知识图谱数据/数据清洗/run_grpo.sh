#!/bin/bash

# ======================================================================
# 🚀 医疗大模型 GRPO 强化学习启动脚本 (极速出图/防过拟合净化版)
# ======================================================================

NUM_GPUS=1
MODEL_PATH="/root/autodl-tmp/MedicalGPT/merged-qwen2.5-medical-7b"  
RM_PATH="/root/autodl-tmp/MedicalGPT/outputs-rm-qwen-96g"  
DATA_DIR="/root/autodl-tmp/MedicalGPT/data/grpo" 
OUTPUT_DIR="/root/autodl-tmp/MedicalGPT/outputs-medical-grpo-1"

# ⚠️ 启动引擎 (核心参数区：参数之间绝对不能加注释，已彻底净化)
torchrun --nproc_per_node $NUM_GPUS grpo_training.py \
    --model_name_or_path $MODEL_PATH \
    --reward_model_name_or_path $RM_PATH \
    --train_file_dir $DATA_DIR \
    --output_dir $OUTPUT_DIR \
    --dataset_name "json" \
    --max_completion_length 1024 \
    --num_generations 8 \
    --beta 0.02 \
    --temperature 0.8 \
    --top_p 0.9 \
    --per_device_train_batch_size 4 \
    --per_device_eval_batch_size 8 \
    --generation_batch_size 8 \
    --gradient_accumulation_steps 4 \
    --learning_rate 1e-5 \
    --warmup_steps 70 \
    --lr_scheduler_type "cosine" \
    --num_train_epochs 1 \
    --bf16 True \
    --gradient_checkpointing True \
    --use_peft True \
    --lora_r 64 \
    --lora_alpha 128 \
    --lora_target_modules "all" \
    --logging_steps 1 \
    --logging_first_step True \
    --eval_strategy "no" \
    --save_strategy "steps" \
    --save_steps 50 \
    --report_to tensorboard \
    --save_total_limit 3 

echo "🎉 单卡 GRPO 训练流水线启动成功 / 运行结束!"