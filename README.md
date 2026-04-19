<img src="https://github.com/UNfukashigi/Anima-LoRA-Factory/blob/main/image.png">

# Anima LoRA Factory 🚀
Anima LoRA Factory は、次世代画像生成モデル Anima の LoRA 学習を、プログラミングの知識なしで誰でも簡単に行えるように設計された **ブラウザベースの GUI / Web アプリ** です。特に最新の NVIDIA RTX 50シリーズ (Blackwell / sm_120) への対応や、複雑な環境構築の自動化にこだわっています。

> Anima LoRA Factory is a browser-based GUI / web app for training LoRAs for the next-generation Anima diffusion models. It simplifies the complex setup process and offers native support for the latest NVIDIA RTX 50 Series (Blackwell / sm_120) GPUs.

## 🌟 主な機能 / Key Features
### ✅全自動環境構築 / Auto Setup
start.bat / start.sh、または Web UI のセットアップ機能から、必要な学習エンジン (sd-scripts)、学習依存パッケージ、ハードウェアに最適な PyTorch を **現在の Python 実行環境に対して** 自動的にセットアップします。
### ✅ビジュアルタグエディタ / Visual Tag Editor
画像を見ながら直感的にキャプション（タグ）を編集可能。WD14 Tagger による自動タグ付け機能も内蔵しています。
### ✅リアルタイム進捗 / Real-time Progress
学習の進捗状況をプログレスバーとブラウザのタブタイトルでリアルタイムに確認できます。
### ✅LAN アクセス対応 / LAN Ready
サーバーPCで起動すれば、同一LAN上の他PCからブラウザでアクセスして操作できます。
### ✅Blackwell (RTX 50) 対応 / Blackwell Ready
最新GPUで発生しがちな CUDA エラーを自動検知し、最適な環境（CUDA 13.0 等）を構成します。
### ✅自動シャットダウン / Auto Shutdown
長時間の学習完了後に PC を自動でシャットダウンするオプションを搭載。
### ✅ComfyUI 変換機能 / ComfyUI Conversion
学習完了後、自動的に ComfyUI で即座に使用可能な形式へ変換・出力します。

## 📋 動作要件 / Requirements
- Python: Python 3.10+ (Add to PATH を忘れずに)
- Git: Git
- GPU: NVIDIA GPU (VRAM 8GB以上推奨)

## 🌐 アプリ構成 / App Architecture
- バックエンド: FastAPI (`backend/main.py`)
- フロントエンド: 静的ファイル (`frontend/`)
- 既定の待受: `0.0.0.0:8000`

このため、Anima LoRA Factory はローカル専用のデスクトップアプリではなく、**バックエンドが配信する Web UI をブラウザで使う構成**です。

## 🚀 使い方 / Quick Start
### Windows
1. ダウンロード: このリポジトリを[ダウンロード](https://github.com/UNfukashigi/Anima-LoRA-Factory/archive/refs/heads/main.zip)（または `git clone`）して展開します。
1. 起動: フォルダ内の `start.bat` をダブルクリックします。
1. 初期設定: 黒い画面（コマンドプロンプト）で環境構築が始まります。
1. 起動後: ブラウザで `http://localhost:8000` を開きます。

### Linux
1. ダウンロード: `git clone` などでこのリポジトリを取得します。
1. 起動: `chmod +x start.sh && ./start.sh`
1. 起動後: ブラウザで `http://localhost:8000` を開きます。
1. Debian / Ubuntu 系で system Python が PEP 668 により externally managed の場合、依存は必要に応じて **ユーザー site-packages** にインストールされます。

### Manual start / 手動起動
```bash
python3 backend/setup_check.py
python3 backend/main.py
```

### LAN から他PCで使う / Access from another PC on the same LAN
1. サーバーPCで Anima LoRA Factory を起動します。
1. クライアントPCのブラウザで `http://<server-ip>:8000` を開きます。
1. データセット、モデル、出力先の入力欄には **サーバーPC上のパス** を入力します。

### 学習開始 / Start training
画像フォルダを指定し、必要に応じてタグを編集します。Anima Base Model, VAE, Qwen3 のパスを指定します。「LoRA学習開始」ボタンを押すと、必要なら実行前にランタイム確認が走ったうえでトレーニングが始まります。

## 🚀 How to Use
1. Download: Download or git clone this repository.
1. Launch on Windows with `start.bat`, or on Linux with `chmod +x start.sh && ./start.sh`.
1. Open `http://localhost:8000` in your browser.
1. To use it from another PC on the same LAN, open `http://<server-ip>:8000`.
1. All dataset/model/output paths entered in the UI must exist on the server that is running Anima LoRA Factory.
1. Set your dataset path, configure model paths, and click "Start Training"!

## 🔗 参考・クレジット / References & Credits
このプロジェクトは、以下の素晴らしいリポジトリおよびモデルの成果に基づいています。

- Anima Model: [circlestone-labs/Anima (HuggingFace)](https://huggingface.co/circlestone-labs/Anima)
- Training Engine: [kohya-ss/sd-scripts](https://github.com/kohya-ss/sd-scripts)
- Anima Training Docs: [sd-scripts/anima_train_network.md](https://github.com/kohya-ss/sd-scripts/blob/main/docs/anima_train_network.md)

## 🔑License
This project is licensed under the Apache License 2.0 - see the [LICENSE](LICENSE) file for details.

## 📝 免責事項 / Disclaimer
本ツールを使用して作成されたモデルや、その使用によって生じた損害について、開発者は一切の責任を負いません。 The developer is not responsible for any models created using this tool or any damage caused by its use.

Created by [fukachan.jp](https://fukachan.jp/)
