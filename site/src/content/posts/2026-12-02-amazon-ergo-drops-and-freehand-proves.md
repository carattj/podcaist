---
title: "Amazon Ergo drops, and Freehand proves less is more for AI agent harnesses"
description: "We dive into Amazon's massive 1.1T parameter Ergo model, Baidu's Unlimited-SVG, and a paper arguing that the best agent harnesses decide as little as possible."
pubDate: "2026-12-02T18:23:37Z"
tags:
  - "huggingface"
  - "trends"
  - "daily-digest"
audio: "2026-12-02.mp3"
---

## Introduction

Welcome back to another daily roundup of what is trending across Hugging Face. Today's data brings a fascinating mix of massive frontier models, clever multimodal compression techniques, and papers challenging how we think about agent harnesses. Let us dive straight into the numbers and source pages.

## Trending models

- **[Amazon-FMR/Ergo](https://huggingface.co/Amazon-FMR/Ergo)**: Amazon's new frontier open-weights model for software engineering and agentic workflows is a massive 1.1 trillion parameter mixture-of-experts with 55 billion active parameters and a 1 million token context window. It scores 74.2% on DeepSWE and hits over 400 output tokens per second on Amazon Bedrock.
- **[baidu/Unlimited-SVG](https://huggingface.co/baidu/Unlimited-SVG)**: This multimodal model redraws any image as a structured, editable SVG using just 0.5B activated parameters. Built on DeepSeek-OCR, it uses a DeepEncoder to compress a 2048x2048 image into just 1024 vision tokens, solving the long-context bottleneck for complex vector graphics.
- **[thinkingmachines/Inkling-2-Mini](https://huggingface.co/thinkingmachines/Inkling-2-Mini)**: A general-purpose multimodal model using a 24-layer decoder-only transformer with sparse MoE layers, where the middle 12 layers run three times with shared weights. Released under Apache 2.0, it fits into local hardware like a 32GB Mac while packing a heavy architectural punch.

## Datasets & Spaces

Data and interactive demos are leaning heavily into simulation and vision today. **[Vyber07/cyber-security](https://huggingface.co/datasets/Vyber07/cyber-security)** leads the dataset trends, while NVIDIA's **[nvidia/simready-assets](https://huggingface.co/datasets/nvidia/simready-assets)** provides simulation-ready assets for 3D projects. Over in Spaces, **[kandinskylab/Kandinsky-ImageSR-2.0-Demo](https://huggingface.co/spaces/kandinskylab/Kandinsky-ImageSR-2.0-Demo)** showcases one-step image enhancement and super-resolution with a slick before/after slider interface, alongside Baidu's live SVG generation demo.

## Papers worth reading

- **[Freehand: The Bitter Lesson Comes to Agent Harnesses](https://huggingface.co/papers/2612.02442)**: Argues that as models grow stronger, rigid presets become cages, showing that a minimal harness letting frontier models decide everything beats first-party tools like Codex and Claude Code.
- **[EvalOpt: Evolving Evaluators for Open-Ended Tasks with Human Feedback](https://huggingface.co/papers/2612.02431)**: Introduces a framework that evolves task-dependent evaluators from human feedback while keeping base-weights fixed, outperforming existing baselines across 19 domains.
- **[Sage-Med-Harness: Scaling Medical Agents with a Co-Evolving Component Ecosystem](https://huggingface.co/papers/2612.02356)**: Builds medical agents on demand by pairing over 10,000 standardized biomedical components with a co-evolving harness composer.

Stay curious, and we will see you back here tomorrow for the next batch of trends.
