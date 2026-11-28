# -*- coding: utf-8 -*-
"""
@author: Custom Medical GRPO Mod
@description: Train Medical model with GRPO rl algo using Composite Rewards, Length Penalty & Checkpoint Resuming.
"""
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Optional
import re
import difflib
from datasets import load_dataset
import torch
from collections import Counter
from loguru import logger
from transformers import (
    AutoTokenizer, 
    AutoModelForCausalLM, 
    AutoModelForSequenceClassification, 
    BitsAndBytesConfig
)
from transformers.trainer_utils import get_last_checkpoint
from transformers.integrations import is_deepspeed_zero3_enabled
from trl import GRPOConfig, GRPOTrainer, ModelConfig, TrlParser
from peft import LoraConfig, TaskType, get_peft_model

os.environ["TOKENIZERS_PARALLELISM"] = "FALSE"
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"


@dataclass
class ScriptArguments:
    tokenizer_name_or_path: Optional[str] = field(default=None, metadata={"help": "The tokenizer for weights initialization."})
    dataset_name: Optional[str] = field(default="json", metadata={"help": "The name of the dataset to use."})
    train_file_dir: Optional[str] = field(default=None, metadata={"help": "Directory containing training files."})
    train_samples: Optional[int] = field(default=-1, metadata={"help": "Number of samples to train on, -1 for all"})
    subset_name: Optional[str] = field(default="main")
    dataset_splits: Optional[str] = field(default="train", metadata={"help": "Split name"})
    preprocessing_num_workers: Optional[int] = field(default=10)
    qlora: bool = field(default=False, metadata={"help": "Whether to use qlora"})
    reward_model_name_or_path: Optional[str] = field(default=None, metadata={"help": "The path to your trained 96G Medical Reward Model."})


def extract_answer(text):
    if text is None: return ""
    match = re.search(r'<answer>(.*?)</answer>', text, re.DOTALL | re.IGNORECASE)
    if match: return match.group(1).strip()
    return text.strip()

# =================================================================================
# 医疗 GRPO 四大复合奖励函数
# =================================================================================
def format_reward(completions, **kwargs):
    """奖励1：严格格式约束 (0.1分保底)"""
    pattern = r"^<think>.*?</think>\s*<answer>.*?</answer>$"
    completion_contents = [completion[0]["content"] for completion in completions]
    matches = [re.match(pattern, content, re.DOTALL | re.IGNORECASE) for content in completion_contents]
    return [0.1 if match else 0.0 for match in matches]

def accuracy_reward(completions, answer, **kwargs):
    """奖励2：病历结论准确度 (核心 1.0分)"""
    contents = [completion[0]["content"] for completion in completions]
    rewards = []
    for content, sol in zip(contents, answer):
        pred_answer = extract_answer(content)
        if not pred_answer:
            rewards.append(-1.0) 
            continue
        similarity = difflib.SequenceMatcher(None, pred_answer, sol).ratio()
        rewards.append(1.0 if similarity >= 0.8 else similarity)
    return rewards

def length_penalty_reward(completions, **kwargs):
    """
    奖励3：退居二线的长度安全网
    留出充足的 400 字“人情味缓冲区”，超过 400 字才开始温和扣分。
    """
    rewards = []
    safe_length = 400  
    for completion in completions:
        text_length = len(completion[0]["content"])
        if text_length <= safe_length:
            rewards.append(0.0) 
        else:
            # 温和惩罚兜底：超过部分每 50 个字扣 0.1 分，最多扣 1 分
            penalty = -0.1 * ((text_length - safe_length) / 50)
            rewards.append(max(-1.0, penalty))
    return rewards

def repetition_penalty_reward(completions, **kwargs):
    """
    奖励4：工业级 N-gram 滑动窗口复读机惩罚 (精准打击，绝不误杀)
    """
    rewards = []
    for completion in completions:
        text = completion[0]["content"]
        
        # 太短的回答不参与复读机检测
        if len(text) < 50:
            rewards.append(0.0)
            continue
            
        # N-gram 策略：以 15 个字符为一个滑动窗口（相当于一个长句）
        n_gram_size = 15
        
        # 将文本切分成所有可能的连续 15 字片段
        ngrams = [text[i : i + n_gram_size] for i in range(len(text) - n_gram_size + 1)]
        
        if not ngrams:
            rewards.append(0.0)
            continue
            
        # 统计出现最频繁的 15字片段
        counter = Counter(ngrams)
        most_common_ngram, count = counter.most_common(1)[0]
        
        # 核心判决规则：正常说话时，极少会有长达 15 个字的句子原样重复 3 次以上
        if count >= 3:
            rewards.append(-3.0)  # 击毙
        else:
            rewards.append(0.0)   # 安全通过
            
    return rewards

SYSTEM_PROMPT = (
    "You are an expert Medical AI Assistant with advanced clinical reasoning capabilities. "
    "First, output your detailed clinical thinking and reasoning process inside <think>...</think> tags. "
    "Finally, provide the precise medical conclusion or recommendation inside <answer>...</answer> tags."
)

def find_all_linear_names(peft_model, int4=False, int8=False):
    cls = torch.nn.Linear
    if int4 or int8:
        import bitsandbytes as bnb
        cls = bnb.nn.Linear4bit if int4 else bnb.nn.Linear8bitLt
    lora_module_names = set()
    for name, module in peft_model.named_modules():
        if isinstance(module, cls):
            if 'lm_head' in name or 'output_layer' in name: continue
            names = name.split('.')
            lora_module_names.add(names[0] if len(names) == 1 else names[-1])
    return sorted(lora_module_names)

def grpo_train(model_args: ModelConfig, script_args: ScriptArguments, training_args: GRPOConfig):
    is_main_process = training_args.local_rank in [-1, 0]

    # 🚀 1. 断点检测核心逻辑
    last_checkpoint = None
    if os.path.isdir(training_args.output_dir):
        last_checkpoint = get_last_checkpoint(training_args.output_dir)
        if last_checkpoint is None and len(os.listdir(training_args.output_dir)) > 0:
            if is_main_process:
                logger.warning(f"Output directory ({training_args.output_dir}) already exists but no valid checkpoint found.")
        elif last_checkpoint is not None:
            if is_main_process:
                logger.info(f"🔄 检测到历史断点！准备从 {last_checkpoint} 恢复训练...")

    resume_from_checkpoint = training_args.resume_from_checkpoint if training_args.resume_from_checkpoint is not None else last_checkpoint

    # 加载 Tokenizer 与数据处理
    tokenizer = AutoTokenizer.from_pretrained(
        script_args.tokenizer_name_or_path if script_args.tokenizer_name_or_path else model_args.model_name_or_path,
        revision=model_args.model_revision, trust_remote_code=model_args.trust_remote_code,
    )
    if tokenizer.pad_token is None: tokenizer.pad_token = tokenizer.eos_token

    if script_args.train_file_dir and os.path.exists(script_args.train_file_dir):
        dataset = load_dataset("json", data_dir=script_args.train_file_dir, split="train")
    else:
        dataset = load_dataset(script_args.dataset_name, script_args.subset_name, split=script_args.dataset_splits)

    if script_args.train_samples > 0:
        dataset = dataset.shuffle(seed=42).select(range(script_args.train_samples))

    def map_dataset(x):
        question = x.get('question', x.get('instruction', ''))
        input_txt = x.get('input', '')
        if input_txt: question += "\n" + input_txt
        answer = x.get('answer', x.get('output', x.get('ground_truth', '')))
        return {
            'prompt': [{'role': 'system', 'content': SYSTEM_PROMPT}, {'role': 'user', 'content': question}],
            'answer': answer
        }

    with training_args.main_process_first(desc="Dataset preparation"):
        dataset = dataset.map(map_dataset, num_proc=script_args.preprocessing_num_workers)

    # 留 5% (约 500 条) 作为验证集
    train_test_split = dataset.train_test_split(test_size=0.05)
    train_dataset, test_dataset = train_test_split["train"], train_test_split["test"]
    
    # 挂载基础奖励函数 (格式 + 准确度 + 长度惩罚 + 复读机惩罚)
    reward_funcs = [format_reward, accuracy_reward, length_penalty_reward, repetition_penalty_reward]    
    
    # 挂载 96G 医疗 RM (奖励4)
    if script_args.reward_model_name_or_path:
        if is_main_process: logger.info(f"Loading custom Medical Reward Model from {script_args.reward_model_name_or_path}")
        rm_tokenizer = AutoTokenizer.from_pretrained(script_args.reward_model_name_or_path)
        reward_model = AutoModelForSequenceClassification.from_pretrained(
            script_args.reward_model_name_or_path, device_map="auto", torch_dtype=torch.bfloat16
        )
        reward_model.eval()

        def medical_rm_reward(prompts, completions, **kwargs):
            rewards = []
            for prompt_dict, completion in zip(prompts, completions):
                user_prompt = prompt_dict[-1]["content"] if isinstance(prompt_dict, list) else str(prompt_dict)
                pred_answer = extract_answer(completion[0]["content"])
                if not pred_answer:
                    rewards.append(0.0)
                    continue
                text = user_prompt + "\n\n" + pred_answer
                inputs = rm_tokenizer(text, return_tensors="pt", truncation=True, max_length=1024).to(reward_model.device)
                with torch.no_grad():
                    score = reward_model(**inputs).logits[0, 0].item()
                    rewards.append(score * 0.5) # RM 权重缩放 0.5
            return rewards
        reward_funcs.append(medical_rm_reward)

    # 模型初始化
    torch_dtype = model_args.dtype if model_args.dtype in ["auto", None] else getattr(torch, model_args.dtype)
    world_size = int(os.environ.get("WORLD_SIZE", "1"))
    ddp = world_size != 1

    quantization_config = None
    if script_args.qlora and (model_args.load_in_4bit or model_args.load_in_8bit):
        quantization_config = BitsAndBytesConfig(
            load_in_4bit=model_args.load_in_4bit, load_in_8bit=model_args.load_in_8bit,
            bnb_4bit_use_double_quant=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch_dtype,
        )

    model_kwargs = dict(
        revision=model_args.model_revision, trust_remote_code=model_args.trust_remote_code,
        attn_implementation=model_args.attn_implementation, dtype=torch_dtype,
        low_cpu_mem_usage=(not is_deepspeed_zero3_enabled()), quantization_config=quantization_config,
    )
    model_kwargs["device_map"] = None if ddp else "auto"
    model = AutoModelForCausalLM.from_pretrained(model_args.model_name_or_path, **model_kwargs)

    if model_args.use_peft:
        target_modules = find_all_linear_names(model, int4=model_args.load_in_4bit, int8=model_args.load_in_8bit)
        peft_config = LoraConfig(
            task_type=TaskType.CAUSAL_LM, target_modules=target_modules,
            inference_mode=False, r=model_args.lora_r,
            lora_alpha=model_args.lora_alpha, lora_dropout=model_args.lora_dropout,
        )
        model = get_peft_model(model, peft_config)
        for param in filter(lambda p: p.requires_grad, model.parameters()):
            param.data = param.data.to(torch.float32)

    if training_args.gradient_checkpointing and getattr(model, "supports_gradient_checkpointing", False):
        model.gradient_checkpointing_enable()
        model.config.use_cache = False
    else:
        model.config.use_cache = True

    trainer = GRPOTrainer(
        model=model, processing_class=tokenizer, reward_funcs=reward_funcs,
        args=training_args, train_dataset=train_dataset,
        eval_dataset=test_dataset if training_args.eval_strategy != "no" else None,
    )
    
    # 🚀 2. 启动训练：传入探测到的断点路径
    if is_main_process and resume_from_checkpoint:
        logger.info(f"🚀 发动机点火：正在从断点 {resume_from_checkpoint} 恢复网络状态、优化器与进度...")
        
    train_result = trainer.train(resume_from_checkpoint=resume_from_checkpoint)

    if is_main_process:
        metrics = train_result.metrics
        trainer.log_metrics("train", metrics)
        trainer.save_metrics("train", metrics)
        trainer.save_state()
        trainer.save_model(training_args.output_dir)
        tokenizer.save_pretrained(training_args.output_dir)

    training_args.distributed_state.wait_for_everyone()

def main():
    parser = TrlParser((ModelConfig, ScriptArguments, GRPOConfig))
    model_args, script_args, training_args = parser.parse_args_and_config()
    grpo_train(model_args, script_args, training_args)

if __name__ == "__main__":
    main()