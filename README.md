# BRC wallet — Personal Full-Node Watch-Only Bitcoin Deck

**[한국어](#ko) · [English](#en) · [日本語](#jp)**

---

<a id="ko"></a>
## 🇰🇷 한국어 안내

**BRC wallet**은 제3자 서버에 내 확장 공개키나 주소를 단 한 번도 노출하지 않고, 본인이 직접 운영하는 **논프룬 비트코인 풀노드와 Electrs 인덱서**에만 100% 연결해 사용하는 개인용 에어갭 워치온리 지갑 데크입니다.

- **3개 언어 즉시 전환**: 상단 `KO` · `EN` · `JP` 버튼으로 한국어, 영어, 일본어 실시간 전환
- **네트워크 이중화 전환**: 상단 `AUTO` · `LOCAL` · `VPN` 버튼으로 내부망과 Tailscale VPN 자동·수동 전환
- **100% 로컬 동작**: 외부 API나 CDN 호출 없이 모든 웹폰트와 스크립트를 로컬에서 직접 서빙하며 `127.0.0.1:8000`에만 바인딩

### 1. 핵심 철학 및 필수 전제 조건
1. **프룬 노드는 지원하지 않습니다**: 과거 블록 데이터를 삭제하는 프룬 노드에서는 기존 지갑의 과거 트랜잭션 전체 리스캔, Electrs 전체 주소 인덱싱, 외부 입력 트랜잭션 역추적 및 **UTXO 계보 Flow 분석**이 불가능합니다. 반드시 전체 블록을 보관하는 **Bitcoin Core 풀노드**와 **Electrs 인덱서**가 동기화되어 있어야 합니다.
2. **개인키와 풀노드의 완전 분리**: 개인키는 네트워크와 격리된 에어갭 하드웨어 서명기에만 보관하고, 이 앱과 풀노드는 잔액 검증, 입금 주소 파생, UTXO 출처 계보 관리, 미서명 PSBT 생성 및 서명된 트랜잭션 브로드캐스트만 수행합니다.
3. **범용 풀노드 호환**: 표준 Bitcoin Core JSON-RPC `:8332` 및 Electrum 프로토콜 서버 `:50001`을 사용하는 모든 개인 풀노드와 호환됩니다.

### 2. 주요 기능
- **스크립트 및 다중서명 지원**: 단일서명 `BIP44`, `BIP49`, `BIP84`, `BIP86` 및 다중서명 `M-of-N` `BIP48 P2WSH`, `BIP48 P2SH-P2WSH`, `Legacy P2SH`, SLIP-132 자동 변환
- **에어갭 QR 및 PSBT 파이프라인**: 웹캠 스캔 및 QR 이미지 업로드, 정적 QR 및 애니메이션 `BC-UR` 멀티프레임 QR 인코딩·디코딩, 코인 컨트롤, `OP_RETURN`, `RBF`, `UTXO 재구성`
- **UTXO 출처 라벨 계보 전파 및 Flow DAG 그래프**: `Non-KYC`, `KYC`, `P2P`, `Mining`, `Mixed` 태그 하위 자동 전파, 자금 혼합 오염 사전 경고, 대화형 SVG DAG 그래프 역추적·정방향 추적

### 3. 풀노드 측 사전 준비
1. **Bitcoin Core RPC `:8332`**: `bitcoin.conf`에 `server=1` 및 접속 PC 대역의 `rpcallowip=192.168.0.0/16`, `rpcallowip=100.64.0.0/10` 허용
2. **Electrs TCP `:50001`**: 로컬 및 Tailscale 인터페이스에서 `:50001` TCP 포트 접속 허용

### 4. OS별 실행 및 초기 설정
첫 실행 시 **Python 3.12 확인 및 설치 → 웹폰트 확인 → `.env` 생성 → `venv` 구축 및 패키지 설치 → 앱 창 실행**까지 4단계가 자동 진행됩니다. 앱 창을 닫으면 로컬 서버와 터미널도 함께 종료됩니다.
- **Windows**: `run.bat` 더블클릭 또는 터미널 실행
- **Linux**: `./run.sh` 실행
- **macOS**: `run.command` 더블클릭 또는 `./run.sh` 실행
- **노드 연결 설정**: 첫 실행 시 **NODE CONNECTION** 설정 창이 자동 팝업되며, 상단 `Core · Electrs` 상태 표시줄을 클릭해 언제든 로컬 호스트, VPN 호스트, 포트, RPC 아이디·비밀번호를 변경할 수 있습니다.
- **선택적 단일 실행파일 빌드**: 코드 수정을 마친 뒤 단일 실행파일이 필요할 때만 Windows는 `build.bat`, Linux·macOS는 `./build.sh`를 실행합니다.

### 5. AI 코딩 툴 자동 세팅 프롬프트
```text
이 BRC wallet 저장소를 내 현재 OS와 개인 비트코인 풀노드 환경에 맞게 세팅해줘.
1. GEMINI.md 규칙을 먼저 읽고 준수해.
2. 현재 OS를 확인하고 Python 3.12 기반 ./venv 가상환경과 requirements.txt 패키지가 정상 설치되어 있는지 확인해.
3. Tailscale이 설치되어 있다면 활성화된 내 풀노드 피어 IP를 찾아 알려주고, 8332 포트와 50001 포트 연결 가능 여부를 점검해.
4. .env 파일에 NODE_HOST_LOCAL과 NODE_HOST_VPN을 설정하고, RPC 인증 및 Electrs 버전 응답이 정상인지 테스트한 뒤 실행 준비를 마쳐줘.
```

---

<a id="en"></a>
## 🇺🇸 English Guide

**BRC wallet** is a self-sovereign, air-gapped watch-only Bitcoin deck that connects 100% exclusively to your own **non-pruned Bitcoin Core full node and Electrs indexer**, never exposing your extended public keys or addresses to any third-party server.

- **Instant Tri-Lingual UI**: Switch live between Korean, English, and Japanese via the top `KO` · `EN` · `JP` toggle
- **Dual Network Routing**: Switch automatically or manually between LAN and Tailscale VPN via `AUTO` · `LOCAL` · `VPN`
- **100% Local Execution**: Zero external API or CDN calls; all webfonts and scripts are bundled locally and bound strictly to `127.0.0.1:8000`

### 1. Core Philosophy & Strict Prerequisites
1. **Pruned Nodes Are Not Supported**: Pruned nodes discard historical block data, making full wallet rescans, Electrs full-address indexing, upstream input tracing, and **UTXO lineage Flow analysis** impossible. You must run a fully synced **non-pruned Bitcoin Core full node** paired with an **Electrs indexer**.
2. **Strict Separation of Private Keys and Full Node**: Private keys remain strictly isolated on your air-gapped hardware signer, while this deck and your full node handle balance verification, address derivation, UTXO lineage management, unsigned PSBT construction, and final transaction broadcast.
3. **Universal Full-Node Compatibility**: Works with any personal full node exposing standard Bitcoin Core JSON-RPC `:8332` and Electrum TCP protocol `:50001`.

### 2. Key Features
- **Script & Multisig Support**: Single-sig `BIP44`, `BIP49`, `BIP84`, `BIP86` and Multisig `M-of-N` `BIP48 P2WSH`, `BIP48 P2SH-P2WSH`, `Legacy P2SH` with automatic SLIP-132 conversion
- **Air-Gapped QR & PSBT Pipeline**: Live webcam scanner and QR image decoder supporting static QR and animated multi-frame `BC-UR`, manual Coin Control, `OP_RETURN`, `RBF` fee bumping, and `UTXO Reshaping`
- **Automatic UTXO Source-Tag Lineage & Interactive Flow DAG**: Automatic downstream propagation of `Non-KYC`, `KYC`, `P2P`, `Mining`, and `Mixed` tags, privacy contamination warnings when merging distinct tags, and interactive backward/forward tracing on the SVG DAG canvas

### 3. Full-Node Preparation
1. **Bitcoin Core RPC `:8332`**: Enable `server=1` in `bitcoin.conf` and allow your client subnet via `rpcallowip=192.168.0.0/16` and `rpcallowip=100.64.0.0/10`
2. **Electrs TCP `:50001`**: Ensure Electrs accepts TCP connections on port `:50001` over your LAN and Tailscale interfaces

### 4. One-Click Launch & Initial Setup
On first launch, the launcher automatically runs a 4-stage pipeline: **Python 3.12 verification/install → Webfont check → `.env` creation → `venv` & package installation → App window launch**. Closing the app window automatically stops the local server and closes the terminal.
- **Windows**: Double-click `run.bat` or run it in a terminal
- **Linux**: Run `./run.sh`
- **macOS**: Double-click `run.command` in Finder or run `./run.sh`
- **Node Connection Settings**: On first run, the **NODE CONNECTION** modal opens automatically. You can click the top `Core · Electrs` status pill anytime to configure Local Host, VPN Host, ports, and RPC credentials.
- **Optional Single-Binary Build**: After customizing the source code, run `build.bat` on Windows or `./build.sh` on Linux/macOS if you want a standalone executable in `dist/`.

### 5. AI Coding Agent Setup Prompt
```text
Set up this BRC wallet repository for my current OS and personal Bitcoin full node environment.
1. Read and follow all rules in GEMINI.md first.
2. Detect my OS, ensure a Python 3.12 virtual environment exists at ./venv, and verify all packages in requirements.txt are installed.
3. If Tailscale is installed, find my active full-node peer IP and test TCP connectivity on ports 8332 and 50001.
4. Configure NODE_HOST_LOCAL and NODE_HOST_VPN in .env, verify Bitcoin Core RPC authentication and Electrs version response, and confirm the app is ready to launch.
```

---

<a id="jp"></a>
## 🇯🇵 日本語ガイド

**BRC wallet**は、第三者のサーバーに拡張公開鍵やアドレスを一切公開せず、ご自身で運用する**非プルーニング・ビットコインフルノードとElectrsインデクサー**のみに100%接続して使用する、個人用エアギャップ・ウォッチオンリーウォレットデッキです。

- **3言語リアルタイム切替**: 上部の `KO` · `EN` · `JP` ボタンで韓国語・英語・日本語を即時切替
- **デュアルネットワーク切替**: 上部の `AUTO` · `LOCAL` · `VPN` ボタンでLANとTailscale VPNを自動・手動切替
- **100%ローカル動作**: 外部APIやCDN通信を一切行わず、フォントとスクリプトをすべてローカル配信し `127.0.0.1:8000` のみにバインド

### 1. 基本理念と必須前提条件
1. **プルーニングノードは非対応です**: 過去のブロックデータを削除するプルーニングノードでは、ウォレット全体の過去トランザクション再スキャン、Electrsの全アドレスインデックス、外部入力トランザクションの遡及追跡、および**UTXO系譜Flow分析**ができません。必ず全ブロックを保持する**Bitcoin Coreフルノード**と**Electrsインデクサー**が同期されている必要があります。
2. **秘密鍵とフルノードの完全分離**: 秘密鍵はネットワークから隔離されたエアギャップ署名機にのみ保管し、本アプリとフルノードは残高検証、受取アドレス派生、UTXO出所系譜管理、未署名PSBT作成、および署名済トランザクションのブロードキャストのみを行います。
3. **汎用フルノード互換**: 標準のBitcoin Core JSON-RPC `:8332` と Electrum TCPプロトコル `:50001` を提供するすべての個人フルノードと互換性があります。

### 2. 主な機能
- **スクリプトおよびマルチシグ対応**: シングルシグ `BIP44`, `BIP49`, `BIP84`, `BIP86` およびマルチシグ `M-of-N` `BIP48 P2WSH`, `BIP48 P2SH-P2WSH`, `Legacy P2SH`、SLIP-132自動変換
- **エアギャップQRおよびPSBTパイプライン**: WebカメラスキャンとQR画像読取、静的QRとアニメーション `BC-UR` マルチフレームQRのエンコード・デコード、コインコントロール、`OP_RETURN`、`RBF`、`UTXO再構成`
- **UTXOソースタグ自動伝播とFlow DAGグラフ**: `Non-KYC`, `KYC`, `P2P`, `Mining`, `Mixed` タグの下流自動伝播、異なる出所タグ結合時の資金混合警告、対話型SVG DAGグラフでの遡及・順方向追跡

### 3. フルノード側の事前準備
1. **Bitcoin Core RPC `:8332`**: `bitcoin.conf` で `server=1` を有効にし、`rpcallowip=192.168.0.0/16` および `rpcallowip=100.64.0.0/10` を許可
2. **Electrs TCP `:50001`**: LANおよびTailscaleインターフェースから `:50001` TCPポートへの接続を許可

### 4. OS別起動方法と初期設定
初回起動時に **Python 3.12 確認・インストール → Webフォント確認 → `.env` 生成 → `venv` 構築・パッケージ導入 → アプリウィンドウ起動** の4段階が自動実行されます。アプリウィンドウを閉じるとローカルサーバーとターミナルも自動的に終了します。
- **Windows**: `run.bat` をダブルクリック、またはターミナルで実行
- **Linux**: `./run.sh` を実行
- **macOS**: Finderで `run.command` をダブルクリック、または `./run.sh` を実行
- **ノード接続設定**: 初回起動時に **NODE CONNECTION** 設定画面が自動で開きます。上部の `Core · Electrs` ステータスバーをクリックすれば、いつでもローカルホスト、VPNホスト、ポート、RPC認証情報を変更できます。
- **単一実行ファイルの任意ビルド**: コードのカスタマイズ完了後に単一実行ファイルが必要な場合のみ、Windowsは `build.bat`、Linux・macOSは `./build.sh` を実行してください。

### 5. AIコーディングツール自動セットアッププロンプト
```text
この BRC wallet リポジトリを、現在のOSと個人のビットコインフルノード環境に合わせてセットアップしてください。
1. 最初に GEMINI.md のルールを読み、遵守してください。
2. 現在のOSを確認し、Python 3.12 ベースの ./venv 仮想環境と requirements.txt のパッケージが正常にインストールされているか確認してください。
3. Tailscale がインストールされている場合は、アクティブなフルノードピアIPを特定し、8332番ポートと50001番ポートのTCP接続を確認してください。
4. .env ファイルに NODE_HOST_LOCAL と NODE_HOST_VPN を設定し、Bitcoin Core RPC 認証と Electrs のバージョン応答をテストして起動準備を完了してください。
```

---

## License

- **BRC wallet Source Code**: MIT License — Copyright (c) 2026 jhlee3128-brc. Provided AS-IS, without warranty of any kind.
- **Bundled Font**: JetBrains Mono (`frontend/fonts/`) — Copyright (c) 2020 JetBrains s.r.o., licensed under the SIL Open Font License 1.1.
