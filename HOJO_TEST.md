# Hojo-TTS-Light-40M V2 独立测试

本测试只验证 Hojo 官方 40M V2 ONNX 推理，不修改 Matcha、tts_server、OpenSL ES 播放器或 OpenCode 插件。

## 为什么第一轮采用官方 Python 推理实现

Hojo 40M V2 的 LM 和 Fine Local ONNX 权重以 BF16 保存。官方 CPU 路径需要通过 ONNX protobuf 将 BF16 权重提升为 FP32，再由 ONNX Runtime 加载；还需要解析 tokenizer.json 和 voice.npz。单独用 C++ 创建几个 ONNX Session 并不能完成 TTS 推理。

因此第一轮直接使用 Hojo 官方 onnx_model.py，并调用 Termux 原生 ONNX Runtime Python 包（若当前环境可用）。这能先验证模型本身在手机 CPU 上能否生成 WAV，避免把 C++ 移植问题和模型兼容性混在一起。验证成功后再决定是否值得做纯 C++ 移植。

## 模型下载

模型仓库：HojoAI/Hojo-TTS-Light-40M-V2

在项目根目录准备 ./hojo-models/，下载以下完整文件：

- Hojo-TTS-Light-40M-llm.onnx
- Hojo-TTS-Light-40M-fine_local.onnx
- Hojo-TTS-Light-40M-decoder.onnx
- Hojo-TTS-Light-40M-voice.npz
- config.json
- tokenizer.json
- tokenizer_config.json

可由测试程序自动下载（需要 huggingface_hub）：

    python ./hojo_test.py --download --threads 1

也可以提前使用 Hugging Face CLI 下载：

    hf download HojoAI/Hojo-TTS-Light-40M-V2 --local-dir ./hojo-models

模型文件总量约 252MB。不要把模型文件提交进 Git。

## Termux 依赖

运行环境需要 Python、NumPy、ONNX、ONNX Runtime Python 绑定和 Hugging Face Tokenizers。

优先使用 Termux 仓库提供的原生 python-onnxruntime，不能安装面向 glibc Linux 的 manylinux wheel。官方模型代码还需要 onnx 包执行 BF16 → FP32 转换；tokenizers 用于 tokenizer.json。

注意：
- 官方 40M README 要求 NumPy <2，本测试遇到 NumPy 2.x 时会给出兼容性警告，但仍尝试运行。
- onnx_model.py 会在加载时把 BF16 LM / Fine Local 图转换为 FP32 内存模型，峰值内存会明显高于模型文件大小。
- 设备内存不足、ONNX 算子不支持、Python 包缺失时，测试会在对应阶段给出错误，不会触碰现有 TTS 服务。

## 运行

    python ./hojo_test.py --download --models-dir ./hojo-models --threads 1

默认分别合成：
- 中文女声 hojo_zh_f_01
- 英文女声 hojo_en_f_01

输出：
- hojo-test-output/zh_hojo_zh_f_01.wav
- hojo-test-output/en_hojo_en_f_01.wav
- hojo-test-output/report.json

单独测试某种语言：

    python ./hojo_test.py --skip-en
    python ./hojo_test.py --skip-zh

更换音色或文本：

    python ./hojo_test.py --zh-voice hojo_zh_f_02 --en-voice hojo_en_f_02 --zh-text "你好，这是中文合成测试。" --en-text "Hello, this is an English synthesis test."

## 指标说明

- 模型加载耗时
- 中文、英文生成耗时
- 输出采样率、样本数、音频时长
- RTF = 合成耗时 / 输出音频时长；小于 1 表示快于实时
- 进程 CPU 时间
- 峰值 RSS
- ONNX Runtime 版本和 Execution Providers

此测试只输出 WAV，不启动 HTTP 服务、不播放声音、不占用 8080 端口，也不改变现有 Matcha 模型配置。
