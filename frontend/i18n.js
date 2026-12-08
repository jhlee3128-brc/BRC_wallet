// ==========================================================================
// BRC wallet — Tri-Lingual Localization Engine (KO · EN · JP)
// Concise, zero-parenthesis UI labels and dynamic string translator
// ==========================================================================

(function () {
  const I18N_EXACT = {
    // Navigation & Topbar
    "대시보드": { ko: "대시보드", en: "Dashboard", jp: "ダッシュボード" },
    "거래 내역": { ko: "거래 내역", en: "Transactions", jp: "取引履歴" },
    "받기": { ko: "받기", en: "Receive", jp: "受取" },
    "보내기": { ko: "보내기", en: "Send", jp: "送金" },
    "UTXO 관리": { ko: "UTXO 관리", en: "UTXOs", jp: "UTXO管理" },
    "UTXO Flow": { ko: "UTXO Flow", en: "UTXO Flow", jp: "UTXO Flow" },
    "활성 지갑 선택": { ko: "활성 지갑 선택", en: "Select Active Vault", jp: "ウォレット選択" },
    "지갑 및 테마 설정": { ko: "지갑 및 테마 설정", en: "Vault & Theme Settings", jp: "ウォレット・テーマ設定" },
    "노드 연결 상태": { ko: "노드 연결 상태", en: "Node Connection Status", jp: "ノード接続状態" },
    "Core · Electrs 연결됨": { ko: "Core · Electrs 연결됨", en: "Core · Electrs Online", jp: "Core · Electrs 接続済" },
    "Core 연결됨 · Electrs 오프라인": { ko: "Core 연결됨 · Electrs 오프라인", en: "Core Online · Electrs Offline", jp: "Core 接続済 · Electrs 未接続" },
    "노드 오프라인": { ko: "노드 오프라인", en: "Node Offline", jp: "ノード未接続" },
    "전체 지갑 합산 잔액 (클릭하여 BTC / SATS 전환)": { ko: "전체 잔액 · 단위 전환", en: "Total Balance · Toggle Unit", jp: "合計残高・単位切替" },
    "프라이버시 스텔스 모드": { ko: "스텔스 모드", en: "Stealth Mode", jp: "ステルスモード" },
    "수동 새로고침": { ko: "새로고침", en: "Sync Node", jp: "同期更新" },

    // Overview Tab
    "블록체인 동기화율": { ko: "동기화율", en: "Sync Progress", jp: "同期率" },
    "연결 실패": { ko: "연결 실패", en: "Offline", jp: "接続失敗" },
    "빠름 (~2블록)": { ko: "빠름", en: "Fast", jp: "高速" },
    "보통 (~6블록)": { ko: "보통", en: "Normal", jp: "標準" },
    "느림 (~24블록)": { ko: "느림", en: "Slow", jp: "低速" },
    "빠름": { ko: "빠름", en: "Fast", jp: "高速" },
    "보통": { ko: "보통", en: "Normal", jp: "標準" },
    "느림": { ko: "느림", en: "Slow", jp: "低速" },
    "지갑 이름": { ko: "지갑 이름", en: "Vault", jp: "ウォレット名" },
    "유형": { ko: "유형", en: "Type", jp: "タイプ" },
    "확정 잔액 (BTC / sats)": { ko: "확정 잔액", en: "Confirmed Balance", jp: "確定残高" },
    "확정 잔액": { ko: "확정 잔액", en: "Confirmed Balance", jp: "確定残高" },
    "비중 (%)": { ko: "비중", en: "Share", jp: "比率" },
    "비중": { ko: "비중", en: "Share", jp: "比率" },
    "UTXO 수": { ko: "UTXO 수", en: "UTXOs", jp: "UTXO数" },
    "스캔 상태": { ko: "상태", en: "Status", jp: "状態" },
    "완료": { ko: "완료", en: "Ready", jp: "完了" },
    "언로드 (클릭 시 로드)": { ko: "언로드", en: "Unloaded", jp: "未ロード" },
    "언로드": { ko: "언로드", en: "Unloaded", jp: "未ロード" },
    "활성": { ko: "활성", en: "Active", jp: "選択中" },
    "미포함": { ko: "없음", en: "None", jp: "なし" },
    "MFP: 미포함": { ko: "MFP: 없음", en: "MFP: None", jp: "MFP: なし" },
    "등록된 지갑이 없습니다.": { ko: "등록된 지갑이 없습니다", en: "No vaults registered", jp: "登録されたウォレットはありません" },
    "(등록된 지갑 없음 — + 버튼 클릭)": { ko: "지갑 없음", en: "No Vaults", jp: "ウォレットなし" },

    // Transactions Tab
    "TXID, 주소, 메모, 태그 검색...": { ko: "TXID, 주소, 메모, 태그 검색", en: "Search TXID, address, memo, tag", jp: "TXID・アドレス・メモ・タグ検索" },
    "입력 지우기": { ko: "지우기", en: "Clear", jp: "クリア" },
    "주소 지우기": { ko: "지우기", en: "Clear", jp: "クリア" },
    "금액 지우기": { ko: "지우기", en: "Clear", jp: "クリア" },
    "CSV 내보내기": { ko: "CSV 저장", en: "Export CSV", jp: "CSV出力" },
    "일시 / 블록 ▼": { ko: "일시 / 블록 ▼", en: "Date / Block ▼", jp: "日時 / ブロック ▼" },
    "일시 / 블록 ▲": { ko: "일시 / 블록 ▲", en: "Date / Block ▲", jp: "日時 / ブロック ▲" },
    "일시 / 블록": { ko: "일시 / 블록", en: "Date / Block", jp: "日時 / ブロック" },
    "구분": { ko: "구분", en: "Type", jp: "区分" },
    "출처 태그": { ko: "출처 태그", en: "Source Tag", jp: "ソースタグ" },
    "금액 (BTC) ▼": { ko: "금액 ▼", en: "Amount ▼", jp: "金額 ▼" },
    "금액 (BTC) ▲": { ko: "금액 ▲", en: "Amount ▲", jp: "金額 ▲" },
    "금액 (BTC)": { ko: "금액", en: "Amount", jp: "金額" },
    "금액": { ko: "금액", en: "Amount", jp: "金額" },
    "메모": { ko: "메모", en: "Memo", jp: "メモ" },
    "액션": { ko: "상세", en: "Action", jp: "詳細" },
    "상세": { ko: "상세", en: "Detail", jp: "詳細" },
    "복사": { ko: "복사", en: "Copy", jp: "コピー" },
    "메모 추가": { ko: "메모 추가", en: "Add memo", jp: "メモ追加" },
    "메모 입력 후 Enter": { ko: "메모 입력 후 Enter", en: "Type memo and press Enter", jp: "メモ入力後Enter" },
    "클릭하여 태그 수정": { ko: "태그 수정", en: "Edit tag", jp: "タグ編集" },
    "클릭하여 메모 편집": { ko: "메모 편집", en: "Edit memo", jp: "メモ編集" },
    "조건에 맞는 거래 내역이 없습니다.": { ko: "거래 내역이 없습니다", en: "No transactions found", jp: "取引履歴がありません" },
    "미확정 (Mempool)": { ko: "미확정", en: "Unconfirmed", jp: "未確定" },
    "미확정": { ko: "미확정", en: "Unconfirmed", jp: "未確定" },
    "입금": { ko: "입금", en: "Receive", jp: "入金" },
    "출금": { ko: "출금", en: "Send", jp: "出金" },
    "내부": { ko: "내부", en: "Self", jp: "内部" },
    "거스름돈": { ko: "거스름돈", en: "Change", jp: "お釣り" },
    "외부 주소": { ko: "외부 주소", en: "External", jp: "外部アドレス" },
    "외부": { ko: "외부", en: "External", jp: "外部" },

    // Receive Tab
    "요청 금액 (선택)": { ko: "요청 금액", en: "Requested Amount", jp: "請求金額" },
    "요청 금액": { ko: "요청 금액", en: "Requested Amount", jp: "請求金額" },
    "새 입금 주소 발급": { ko: "새 입금 주소 발급", en: "Issue New Address", jp: "新規アドレス発行" },
    "미사용 입금 주소": { ko: "미사용 입금 주소", en: "Unused Receive Address", jp: "未使用受取アドレス" },
    "순번 #-": { ko: "순번 #-", en: "Index #-", jp: "番号 #-" },
    "주소 미선택": { ko: "주소 미선택", en: "No address selected", jp: "アドレス未選択" },
    "주소 복사": { ko: "주소 복사", en: "Copy Address", jp: "アドレスコピー" },
    "BIP21 URI 복사": { ko: "BIP21 복사", en: "Copy BIP21", jp: "BIP21コピー" },
    "주소": { ko: "주소", en: "Address", jp: "アドレス" },
    "사전 출처 태그": { ko: "출처 태그", en: "Source Tag", jp: "ソースタグ" },
    "메모 / 라벨": { ko: "메모", en: "Memo", jp: "メモ" },
    "누적 입금액": { ko: "누적 입금액", en: "Total Received", jp: "累計入金額" },
    "입금 횟수": { ko: "횟수", en: "Count", jp: "回数" },
    "발급된 주소 내역이 없습니다.": { ko: "발급된 주소가 없습니다", en: "No addresses issued", jp: "発行済アドレスがありません" },
    "사용됨": { ko: "사용됨", en: "Used", jp: "使用済" },
    "미사용": { ko: "미사용", en: "Unused", jp: "未使用" },

    // UTXO Tab
    "UTXO 재구성": { ko: "UTXO 재구성", en: "Reshape UTXOs", jp: "UTXO再構成" },
    "선택한 UTXO로 송금 →": { ko: "선택 UTXO 송금 →", en: "Spend Selected →", jp: "選択UTXOで送金 →" },
    "미동결 전체 선택": { ko: "전체 선택", en: "Select All Unfrozen", jp: "全選択" },
    "상태": { ko: "상태", en: "Status", jp: "状態" },
    "주소 / 구분": { ko: "주소 / 구분", en: "Address / Path", jp: "アドレス / 区分" },
    "금액 (sats / BTC) ▼": { ko: "금액 ▼", en: "Amount ▼", jp: "金額 ▼" },
    "금액 (sats / BTC) ▲": { ko: "금액 ▲", en: "Amount ▲", jp: "金額 ▲" },
    "금액 (sats / BTC)": { ko: "금액", en: "Amount", jp: "金額" },
    "동결 / Flow": { ko: "동결 / Flow", en: "Freeze / Flow", jp: "凍結 / Flow" },
    "보유 중인 UTXO가 없습니다.": { ko: "보유 중인 UTXO가 없습니다", en: "No UTXOs available", jp: "保有UTXOがありません" },
    "동결": { ko: "동결", en: "Freeze", jp: "凍結" },
    "해제": { ko: "해제", en: "Unfreeze", jp: "解除" },
    "↳상속": { ko: "↳상속", en: "↳Inherited", jp: "↳継承" },

    // Flow Tab
    "특정 거래 계보만 집중 보기": { ko: "거래 흐름 선택", en: "Filter Transaction Flow", jp: "取引フロー選択" },
    "전체": { ko: "전체", en: "All", jp: "全体" },
    "미사용 UTXO": { ko: "미사용 UTXO", en: "Unspent UTXOs", jp: "未使用UTXO" },
    "전체 보기": { ko: "전체 보기", en: "Reset View", jp: "全体表示" },
    "확대": { ko: "확대", en: "Zoom In", jp: "拡大" },
    "축소": { ko: "축소", en: "Zoom Out", jp: "縮小" },
    "◇ TX(육각)": { ko: "◇ TX", en: "◇ TX", jp: "◇ TX" },
    "선:": { ko: "선:", en: "Edge:", jp: "線:" },
    "드래그: 이동 · 휠: 줌": { ko: "드래그: 이동 · 휠: 줌", en: "Drag: Pan · Wheel: Zoom", jp: "ドラッグ: 移動 · ホイール: ズーム" },
    "노드를 선택하세요.": { ko: "노드를 선택하세요", en: "Select a node", jp: "ノードを選択してください" },
    "계보 상속 출처": { ko: "상속 출처", en: "Inherited From", jp: "継承元" },
    "저장": { ko: "저장", en: "Save", jp: "保存" },
    "UTXO 동결 토글": { ko: "UTXO 동결 전환", en: "Toggle Freeze", jp: "UTXO凍結切替" },
    "UTXO 동결 해제 (Unfreeze)": { ko: "UTXO 동결 해제", en: "Unfreeze UTXO", jp: "UTXO凍結解除" },
    "UTXO 동결 (Freeze)": { ko: "UTXO 동결", en: "Freeze UTXO", jp: "UTXO凍結" },
    "이 UTXO로 송금": { ko: "이 UTXO로 송금", en: "Spend This UTXO", jp: "このUTXOで送金" },
    "← 이전 출처 추적": { ko: "← 이전 출처 추적", en: "← Trace Backward", jp: "← 前の出所を追跡" },
    "← + 이전 출처 추적": { ko: "← + 이전 출처 추적", en: "← + Trace Backward", jp: "← + 前の出所を追跡" },
    "이후 이동 추적 →": { ko: "이후 이동 추적 →", en: "Trace Forward →", jp: "後の移動を追跡 →" },
    "+ 이후 이동 추적 →": { ko: "+ 이후 이동 추적 →", en: "+ Trace Forward →", jp: "+ 後の移動を追跡 →" },
    "외부 입력 (클릭하여 역추적)": { ko: "외부 입력 · 클릭 시 역추적", en: "External Input · Click to Trace", jp: "外部入力・クリックで追跡" },
    "[NO_TRANSACTION_FLOW] 아직 지갑에 표시할 트랜잭션 흐름이 없습니다.": { ko: "표시할 트랜잭션 흐름이 없습니다", en: "No transaction flow to display", jp: "表示する取引フローがありません" },

    // PSBT Send Tab
    "미서명 PSBT 생성": { ko: "미서명 PSBT 생성", en: "Build Unsigned PSBT", jp: "未署名PSBT作成" },
    "콜드월렛 내보내기 (.psbt / QR)": { ko: "콜드월렛 내보내기", en: "Export to Signer", jp: "署名機へ出力" },
    "콜드월렛 내보내기": { ko: "콜드월렛 내보내기", en: "Export to Signer", jp: "署名機へ出力" },
    "서명 병합 및 브로드캐스트": { ko: "서명 병합 및 전송", en: "Finalize & Broadcast", jp: "署名結合・ブロードキャスト" },
    "처음부터 다시": { ko: "초기화", en: "Reset", jp: "リセット" },
    "초기화": { ko: "초기화", en: "Clear", jp: "クリア" },
    "받는 주소": { ko: "받는 주소", en: "Recipient Address", jp: "送金先アドレス" },
    "QR 스캔": { ko: "QR 스캔", en: "Scan QR", jp: "QRスキャン" },
    "QR 이미지": { ko: "QR 이미지", en: "QR Image", jp: "QR画像" },
    "받는 주소 QR을 카메라에 비춰주세요": { ko: "받는 주소 QR을 비춰주세요", en: "Point camera at recipient QR", jp: "送金先QRをカメラに向けてください" },
    "닫기": { ko: "닫기", en: "Close", jp: "閉じる" },
    "중지": { ko: "중지", en: "Stop", jp: "停止" },
    "송금 금액": { ko: "송금 금액", en: "Amount", jp: "送金金額" },
    "전액 (MAX)": { ko: "전액", en: "MAX", jp: "全額" },
    "전액": { ko: "전액", en: "MAX", jp: "全額" },
    "금액 입력": { ko: "금액 입력", en: "Enter amount", jp: "金額を入力" },
    "sat 단위 입력": { ko: "sat 입력", en: "Amount in sats", jp: "sat単位で入力" },
    "BTC 단위 입력 (예: 0.001)": { ko: "BTC 입력", en: "Amount in BTC", jp: "BTC単位で入力" },
    "OP_RETURN 온체인 메모 (선택)": { ko: "OP_RETURN 온체인 메모", en: "OP_RETURN On-Chain Memo", jp: "OP_RETURN オンチェーンメモ" },
    "OP_RETURN 온체인 메모": { ko: "OP_RETURN 온체인 메모", en: "OP_RETURN On-Chain Memo", jp: "OP_RETURN オンチェーンメモ" },
    "블록체인에 영구 기록할 짧은 메시지 또는 SHA-256 해시 (최대 80바이트)": { ko: "최대 80바이트 메시지 또는 해시", en: "Up to 80-byte message or hash", jp: "最大80バイトのメッセージまたはハッシュ" },
    "사용할 UTXO 선택": { ko: "사용할 UTXO 선택", en: "Coin Control", jp: "使用するUTXO選択" },
    "출금 지갑 선택": { ko: "출금 지갑 선택", en: "Source Vault", jp: "出金ウォレット選択" },
    "자동 선택": { ko: "자동 선택", en: "Auto Select", jp: "自動選択" },
    "자동 UTXO 선택 (동결 제외)": { ko: "자동 선택", en: "Auto Select", jp: "自動選択" },
    "사용 가능한 미동결 UTXO가 없습니다.": { ko: "사용 가능한 UTXO가 없습니다", en: "No spendable UTXOs available", jp: "利用可能なUTXOがありません" },
    "미서명 PSBT 생성 →": { ko: "미서명 PSBT 생성 →", en: "Create Unsigned PSBT →", jp: "未署名PSBT作成 →" },
    "UR QR (콜드월렛)": { ko: "UR QR", en: "UR QR", jp: "UR QR" },
    "UR QR": { ko: "UR QR", en: "UR QR", jp: "UR QR" },
    "단일 Base64 QR": { ko: "Base64 QR", en: "Base64 QR", jp: "Base64 QR" },
    "UR 프레임 생성 중...": { ko: "UR 생성 중...", en: "Encoding UR...", jp: "UR生成中..." },
    "UR 생성 실패": { ko: "UR 생성 실패", en: "UR Encode Failed", jp: "UR生成失敗" },
    "느리게": { ko: "느리게", en: "Slow", jp: "遅く" },
    "빠르게": { ko: "빠르게", en: "Fast", jp: "速く" },
    "일시정지": { ko: "일시정지", en: "Pause", jp: "一時停止" },
    "재생": { ko: "재생", en: "Play", jp: "再生" },
    "다음": { ko: "다음", en: "Next", jp: "次へ" },
    "먼저 STEP 01에서 미서명 PSBT를 생성하세요.": { ko: "STEP 01에서 PSBT를 먼저 생성하세요", en: "Create an unsigned PSBT in STEP 01 first", jp: "先にSTEP 01でPSBTを作成してください" },
    ".psbt 파일 다운로드": { ko: ".psbt 다운로드", en: "Download .psbt", jp: ".psbt保存" },
    "Base64 복사": { ko: "Base64 복사", en: "Copy Base64", jp: "Base64コピー" },
    "Hex 복사": { ko: "Hex 복사", en: "Copy Hex", jp: "Hexコピー" },
    "생성된 미서명 PSBT Base64가 표시됩니다...": { ko: "미서명 PSBT Base64", en: "Unsigned PSBT Base64", jp: "未署名PSBT Base64" },
    "← 이전 (수정)": { ko: "← 이전", en: "← Back", jp: "← 戻る" },
    "← 이전 (QR 내보내기)": { ko: "← 이전", en: "← Back", jp: "← 戻る" },
    "← 이전": { ko: "← 이전", en: "← Back", jp: "← 戻る" },
    "콜드월렛 서명 완료 · 다음 →": { ko: "서명 완료 · 다음 →", en: "Signed · Next →", jp: "署名完了・次へ →" },
    "입출력 미리보기 대기": { ko: "미리보기 대기", en: "Awaiting preview", jp: "プレビュー待機中" },
    "대기 중": { ko: "대기 중", en: "Waiting", jp: "待機中" },
    "서명된 PSBT QR을 카메라에 비춰주세요": { ko: "서명된 PSBT QR을 비춰주세요", en: "Point camera at signed PSBT QR", jp: "署名済PSBT QRをカメラに向けてください" },
    "프레임 대기 중...": { ko: "프레임 대기 중...", en: "Waiting for frames...", jp: "フレーム待機中..." },
    "카메라 스캔 대기 중 (정적 QR / 애니메이션 UR 모두 지원)...": { ko: "카메라 스캔 대기 중...", en: "Ready to scan QR / animated UR...", jp: "カメラスキャン待機中..." },
    ".psbt 파일 업로드 (다중서명 병합)": { ko: ".psbt 파일 업로드", en: "Upload Signed .psbt Files", jp: ".psbtファイル選択" },
    ".psbt 파일 업로드": { ko: ".psbt 파일 업로드", en: "Upload Signed .psbt Files", jp: ".psbtファイル選択" },
    "Base64 / Hex 붙여넣기": { ko: "Base64 / Hex 붙여넣기", en: "Paste Base64 / Hex", jp: "Base64 / Hex 貼り付け" },
    "병합 및 검증": { ko: "병합 및 검증", en: "Verify & Combine", jp: "結合・検証" },
    "트랜잭션 브로드캐스트": { ko: "트랜잭션 브로드캐스트", en: "Broadcast Transaction", jp: "トランザクション送信" },
    "내 거스름돈": { ko: "거스름돈", en: "Change", jp: "お釣り" },
    "미서명 PSBT 입출력 미리보기": { ko: "미서명 PSBT 입출력", en: "Unsigned PSBT Inputs & Outputs", jp: "未署名PSBT入出力" },
    "UTXO 재구성 PSBT 입출력 미리보기": { ko: "재구성 PSBT 입출력", en: "Reshape PSBT Inputs & Outputs", jp: "再構成PSBT入出力" },
    "RBF 수수료 인상 PSBT 입출력 미리보기": { ko: "수수료 인상 PSBT 입출력", en: "RBF Fee-Bump PSBT Inputs & Outputs", jp: "RBF手数料引上げPSBT入出力" },
    "✓ 유효한 주소 (validateaddress OK)": { ko: "✓ 유효한 주소", en: "✓ Valid address", jp: "✓ 有効なアドレス" },
    "✓ 유효한 주소": { ko: "✓ 유효한 주소", en: "✓ Valid address", jp: "✓ 有効なアドレス" },
    "✕ 유효하지 않은 주소 형식": { ko: "✕ 유효하지 않은 주소", en: "✕ Invalid address", jp: "✕ 無効なアドレス" },

    // Modals: Register / Manage Wallets / Reshape / RBF / Donate
    "워치온리 지갑 이름": { ko: "지갑 이름", en: "Vault Name", jp: "ウォレット名" },
    "예: 콜드월렛 / 50살 여행 / coldcard_vault": { ko: "지갑 이름 입력", en: "Enter vault name", jp: "ウォレット名を入力" },
    "간편 등록 (확장 공개키)": { ko: "확장 공개키 등록", en: "Extended Public Key", jp: "拡張公開鍵で登録" },
    "고급 등록 (출력 디스크립터)": { ko: "디스크립터 등록", en: "Output Descriptor", jp: "ディスクリプタで登録" },
    "지갑 종류": { ko: "스크립트 유형", en: "Script Type", jp: "スクリプト種別" },
    "자동 감지 (공개키/경로로 자동 판별)": { ko: "자동 감지", en: "Auto Detect", jp: "自動判別" },
    "네이티브 세그윗 (BIP84 — bc1q...)": { ko: "네이티브 세그윗 · BIP84", en: "Native SegWit · BIP84", jp: "Native SegWit · BIP84" },
    "탭루트 (BIP86 — bc1p...)": { ko: "탭루트 · BIP86", en: "Taproot · BIP86", jp: "Taproot · BIP86" },
    "네스티드 세그윗 (BIP49 — 3...)": { ko: "네스티드 세그윗 · BIP49", en: "Nested SegWit · BIP49", jp: "Nested SegWit · BIP49" },
    "레거시 (BIP44 — 1...)": { ko: "레거시 · BIP44", en: "Legacy · BIP44", jp: "Legacy · BIP44" },
    "다중서명 - 네이티브 세그윗 (BIP48 P2WSH)": { ko: "다중서명 · 네이티브 세그윗", en: "Multisig · Native SegWit", jp: "マルチシグ · Native SegWit" },
    "다중서명 - 네스티드 세그윗 (BIP48 P2SH-P2WSH)": { ko: "다중서명 · 네스티드 세그윗", en: "Multisig · Nested SegWit", jp: "マルチシグ · Nested SegWit" },
    "다중서명 - 레거시 (P2SH)": { ko: "다중서명 · 레거시", en: "Multisig · Legacy", jp: "マルチシグ · Legacy" },
    "다중서명 최소 서명 수 (M)": { ko: "필요 서명 수 M", en: "Required Signatures M", jp: "必要署名数 M" },
    "하드월렛 QR 스캔 중...": { ko: "QR 스캔 중...", en: "Scanning QR...", jp: "QRスキャン中..." },
    "+ 서명자 공개키 추가": { ko: "+ 서명자 추가", en: "+ Add Co-Signer", jp: "+ 署名者を追加" },
    "단일서명 확장 공개키": { ko: "확장 공개키", en: "Extended Public Key", jp: "拡張公開鍵" },
    "선택: 마스터 핑거프린트 (예: 73c5da0a)": { ko: "마스터 핑거프린트 8자리 Hex", en: "Master Fingerprint 8-char hex", jp: "マスターフィンガープリント 8桁Hex" },
    "선택: 파생 경로 (예: 84h/0h/0h)": { ko: "파생 경로 84h/0h/0h", en: "Derivation path 84h/0h/0h", jp: "派生パス 84h/0h/0h" },
    "카메라 없음": { ko: "카메라 없음", en: "No Camera", jp: "カメラなし" },
    "멀티패스 디스크립터 (<0;1>/*)": { ko: "멀티패스 디스크립터", en: "Multipath Descriptor", jp: "マルチパスディスクリプタ" },
    "입금 디스크립터 (/0/*)": { ko: "입금 디스크립터", en: "Receive Descriptor", jp: "受取ディスクリプタ" },
    "거스름돈 디스크립터 (/1/*)": { ko: "거스름돈 디스크립터", en: "Change Descriptor", jp: "お釣りディスクリプタ" },
    "블록체인 스캔 시작 시점": { ko: "블록체인 스캔 범위", en: "Blockchain Rescan Range", jp: "ブロックチェーンスキャン範囲" },
    "새 지갑": { ko: "새 지갑", en: "New Wallet", jp: "新規ウォレット" },
    "과거 스캔 생략 (즉시 완료)": { ko: "과거 스캔 생략 (즉시 완료)", en: "Skip history (instant)", jp: "過去スキャン省略（即時完了）" },
    "자동 스캔": { ko: "자동 스캔", en: "Auto Scan", jp: "自動スキャン" },
    "첫 거래 블록 자동 감지": { ko: "첫 거래 블록 자동 감지", en: "Auto-detect first tx block", jp: "初回取引ブロック自動検出" },
    "스캔 시점 지정": { ko: "스캔 시점 지정", en: "Custom Start Date", jp: "スキャン開始日指定" },
    "지정일 이후 스캔": { ko: "지정일 이후 스캔", en: "Scan from date", jp: "指定日以降をスキャン" },
    "워치온리 지갑 생성 및 등록": { ko: "지갑 등록", en: "Register Vault", jp: "ウォレット登録" },
    "지갑 등록 중...": { ko: "지갑 등록 중...", en: "Registering...", jp: "登録中..." },
    "UTXO Flow에서 보기 →": { ko: "UTXO Flow 보기 →", en: "Open in UTXO Flow →", jp: "UTXO Flowで表示 →" },
    "+ 지갑 추가": { ko: "+ 지갑 추가", en: "+ Add Vault", jp: "+ ウォレット追加" },
    "인터페이스 테마": { ko: "테마", en: "Theme", jp: "テーマ" },
    "Dawn Silk (라이트 파스텔)": { ko: "Dawn Silk", en: "Dawn Silk", jp: "Dawn Silk" },
    "Cloud Peach (웜 파스텔)": { ko: "Cloud Peach", en: "Cloud Peach", jp: "Cloud Peach" },
    "Twilight Velvet (다크 파스텔)": { ko: "Twilight Velvet", en: "Twilight Velvet", jp: "Twilight Velvet" },
    "등록된 지갑 목록 (드래그하여 순서 변경)": { ko: "등록된 지갑 목록", en: "Registered Vaults", jp: "登録ウォレット一覧" },
    "드래그하여 순서 변경": { ko: "순서 변경", en: "Drag to reorder", jp: "ドラッグで並替" },
    "정적 QR": { ko: "정적 QR", en: "Static QR", jp: "静的QR" },
    "디스크립터": { ko: "디스크립터", en: "Descriptor", jp: "ディスクリプタ" },
    "디스크립터 복사": { ko: "디스크립터 복사", en: "Copy Descriptor", jp: "ディスクリプタコピー" },
    "재스캔": { ko: "재스캔", en: "Rescan", jp: "再スキャン" },
    "백업": { ko: "백업", en: "Backup", jp: "バックアップ" },
    "이름": { ko: "이름", en: "Rename", jp: "名前変更" },
    "삭제": { ko: "삭제", en: "Delete", jp: "削除" },
    "1개로 통합": { ko: "1개로 통합", en: "Consolidate", jp: "1つに統合" },
    "N개 균등 분할": { ko: "균등 분할", en: "Equal Split", jp: "均等分割" },
    "원하는 수량 분할": { ko: "지정 분할", en: "Custom Split", jp: "カスタム分割" },
    "선택한 모든 UTXO를 내 지갑의 새 미사용 입금 주소 1개로 합칩니다.": { ko: "선택한 UTXO를 새 미사용 입금 주소 1개로 통합합니다", en: "Consolidate selected UTXOs into one unused receive address", jp: "選択したUTXOを未使用受取アドレス1つに統合します" },
    "생성할 UTXO 개수 (2 ~ 20개)": { ko: "분할 개수", en: "Split Count", jp: "分割数" },
    "생성할 출력 금액 목록 (BTC)": { ko: "출력 금액 목록", en: "Output Amounts in BTC", jp: "出力金額リスト" },
    "+ 수량 추가": { ko: "+ 추가", en: "+ Add Output", jp: "+ 出力追加" },
    "BTC 수량": { ko: "BTC 금액", en: "BTC Amount", jp: "BTC金額" },
    "재구성 PSBT 생성 → 보내기 탭으로 이동": { ko: "재구성 PSBT 생성 →", en: "Create Reshape PSBT →", jp: "再構成PSBT作成 →" },
    "수수료 인상 PSBT 생성 → 콜드월렛 서명": { ko: "수수료 인상 PSBT 생성 →", en: "Create RBF PSBT →", jp: "手数料引上げPSBT作成 →" },

    // Toasts, Alerts, Dialogs & Inline Dynamic Strings
    "내 입금": { ko: "입금", en: "Receive", jp: "入金" },
    "내보낼 거래 내역이 없습니다.": { ko: "내보낼 거래 내역이 없습니다", en: "No transactions to export", jp: "出力する取引履歴がありません" },
    "[CSV_EXPORT] 거래 내역 CSV 파일이 저장되었습니다.": { ko: "CSV 파일 저장 완료", en: "CSV file exported", jp: "CSVファイルを保存しました" },
    "재구성할 UTXO를 1개 이상 선택하세요.": { ko: "재구성할 UTXO를 선택하세요", en: "Select at least 1 UTXO to reshape", jp: "再構成するUTXOを選択してください" },
    "[RESHAPE_PSBT] UTXO 재구성 PSBT가 생성되었습니다. 서명 후 브로드캐스트하세요.": { ko: "재구성 PSBT 생성 완료", en: "Reshape PSBT created", jp: "再構成PSBTを作成しました" },
    "[ELECTRS_FORWARD] 스크립트 해시 기반 이후 소비 이력 조회 중...": { ko: "이후 소비 이력 조회 중...", en: "Tracing forward spend...", jp: "後の消費履歴を追跡中..." },
    "아직 소비되지 않은 출력입니다.": { ko: "아직 미사용 출력입니다", en: "Output is still unspent", jp: "まだ未使用の出力です" },
    "[TRACE_COMPLETE] 과거 1단계 부모 트랜잭션 및 입력 노드가 왼쪽으로 확장되었습니다.": { ko: "이전 출처 추적 완료", en: "Parent transaction traced", jp: "前の出所を追跡しました" },
    "[RESET] 보내기 작업이 초기화되었습니다.": { ko: "보내기 초기화 완료", en: "Send form reset", jp: "送金フォームをリセットしました" },
    "받는 비트코인 주소를 입력하세요.": { ko: "받는 주소를 입력하세요", en: "Enter recipient Bitcoin address", jp: "送金先アドレスを入力してください" },
    "OP_RETURN 메시지는 UTF-8 기준 80바이트 이하로 입력하세요.": { ko: "OP_RETURN은 80바이트 이하로 입력하세요", en: "OP_RETURN must be 80 bytes or less", jp: "OP_RETURNは80バイト以下で入力してください" },
    "송금 금액은 546 sats를 초과해야 합니다.": { ko: "송금 금액은 546 sats를 초과해야 합니다", en: "Amount must exceed 546 sats", jp: "送金金額は546 satsを超える必要があります" },
    "[RBF_PSBT] 수수료 인상 PSBT가 생성되었습니다. 콜드월렛으로 서명 후 브로드캐스트하세요.": { ko: "수수료 인상 PSBT 생성 완료", en: "RBF fee-bump PSBT created", jp: "RBF手数料引上げPSBTを作成しました" },
    "서명된 PSBT 파일을 업로드하거나 Base64/Hex를 붙여넣으세요.": { ko: "서명된 PSBT를 입력하세요", en: "Upload signed PSBT or paste Base64/Hex", jp: "署名済PSBTを入力してください" },
    "QR에서 유효한 xpub/ypub/zpub을 찾지 못했습니다.": { ko: "유효한 확장 공개키를 찾지 못했습니다", en: "No valid extended public key found in QR", jp: "有効な拡張公開鍵が見つかりません" },
    "[QR_SCANNED] 하드월렛 공개키 인식 완료": { ko: "공개키 QR 인식 완료", en: "Public key QR scanned", jp: "公開鍵QRを読み取りました" },
    "유효하지 않은 공개키입니다.": { ko: "유효하지 않은 공개키입니다", en: "Invalid public key", jp: "無効な公開鍵です" },
    "스캔 시작 날짜를 선택하세요.": { ko: "스캔 시작 날짜를 선택하세요", en: "Select a rescan start date", jp: "スキャン開始日を選択してください" },
    "[REORDERED] 지갑 순서가 저장되었습니다.": { ko: "지갑 순서 저장 완료", en: "Vault order saved", jp: "ウォレット順序を保存しました" },
    "[BACKUP_OK] 지갑 디스크립터 백업 파일이 저장되었습니다.": { ko: "디스크립터 백업 저장 완료", en: "Descriptor backup saved", jp: "ディスクリプタバックアップを保存しました" },
    "[RENAMED] 지갑 이름이 변경되었습니다.": { ko: "지갑 이름 변경 완료", en: "Vault renamed", jp: "ウォレット名を変更しました" },
    "QR에서 유효한 주소를 읽지 못했습니다.": { ko: "유효한 주소 QR이 아닙니다", en: "No valid address found in QR", jp: "有効なアドレスQRではありません" },
    "[QR_ADDRESS] 받는 주소 QR 입력 완료": { ko: "받는 주소 QR 인식 완료", en: "Recipient address QR scanned", jp: "送金先アドレスQRを読み取りました" },
    "QR 인식 실패": { ko: "QR 인식 실패", en: "QR decode failed", jp: "QR読み取り失敗" },
    "QR에서 유효한 PSBT 데이터를 읽지 못했습니다.": { ko: "유효한 PSBT QR이 아닙니다", en: "No valid PSBT found in QR", jp: "有効なPSBT QRではありません" },
    "[QR_PSBT] 서명된 PSBT QR 인식 완료": { ko: "서명된 PSBT QR 인식 완료", en: "Signed PSBT QR scanned", jp: "署名済PSBT QRを読み取りました" },
    "새 지갑 표시 이름을 입력하세요:": { ko: "새 지갑 이름 입력:", en: "Enter new vault name:", jp: "新しいウォレット名を入力:" },
    "노드 연결 설정": { ko: "노드 연결 설정", en: "Node Settings", jp: "ノード接続設定" },
    "로컬 호스트": { ko: "로컬 호스트", en: "Local Host", jp: "ローカルホスト" },
    "VPN 호스트": { ko: "VPN 호스트", en: "VPN Host", jp: "VPNホスト" },
    "Bitcoin Core RPC 포트": { ko: "Bitcoin Core RPC 포트", en: "Bitcoin Core RPC Port", jp: "Bitcoin Core RPCポート" },
    "Electrs 포트": { ko: "Electrs 포트", en: "Electrs Port", jp: "Electrsポート" },
    "RPC 아이디": { ko: "RPC 아이디", en: "RPC Username", jp: "RPCユーザー名" },
    "RPC 비밀번호": { ko: "RPC 비밀번호", en: "RPC Password", jp: "RPCパスワード" },
    "RPC 비밀번호 입력": { ko: "RPC 비밀번호 입력", en: "Enter RPC Password", jp: "RPCパスワードを入力" },
    "변경 시에만 입력": { ko: "변경 시에만 입력", en: "Leave blank to keep current", jp: "変更時のみ入力" },
    "저장 및 노드 연결": { ko: "저장 및 연결", en: "Save & Connect", jp: "保存して接続" },
    "[NODE_CONFIG] 노드 연결 설정 저장 완료": { ko: "노드 연결 설정 저장 완료", en: "Node connection settings saved", jp: "ノード接続設定を保存しました" },
    "입금 주소": { ko: "입금 주소", en: "Receive Address", jp: "受取アドレス" },
    "클립보드": { ko: "클립보드", en: "Clipboard", jp: "クリップボード" },
    "라이트닝 주소": { ko: "라이트닝 주소", en: "Lightning Address", jp: "ライトニングアドレス" },
    "확장 공개키를 입력하세요.": { ko: "확장 공개키를 입력하세요", en: "Enter an extended public key", jp: "拡張公開鍵を入力してください" },
    "해당 출력은 아직 외부에서 소비(Spend)되지 않은 미사용 상태입니다.": { ko: "아직 미사용 출력입니다", en: "Output is still unspent", jp: "まだ未使用の出力です" },
    "COINBASE (신규 채굴 보상)": { ko: "COINBASE · 채굴 보상", en: "COINBASE · Mining Reward", jp: "COINBASE · マイニング報酬" },
    "레거시 (BIP44)": { ko: "레거시 · BIP44", en: "Legacy · BIP44", jp: "Legacy · BIP44" },
    "네스티드 세그윗 (BIP49)": { ko: "네스티드 세그윗 · BIP49", en: "Nested SegWit · BIP49", jp: "Nested SegWit · BIP49" },
    "네이티브 세그윗 (BIP84)": { ko: "네이티브 세그윗 · BIP84", en: "Native SegWit · BIP84", jp: "Native SegWit · BIP84" },
    "탭루트 (BIP86)": { ko: "탭루트 · BIP86", en: "Taproot · BIP86", jp: "Taproot · BIP86" },
    "일시": { ko: "일시", en: "Date", jp: "日時" },
    "출처태그": { ko: "출처태그", en: "SourceTag", jp: "ソースタグ" },
    "금액(BTC)": { ko: "금액", en: "Amount", jp: "金額" },
    "수수료(sats)": { ko: "수수료", en: "Fee", jp: "手数料" },
    "파일 선택": { ko: "파일 선택", en: "Choose File", jp: "ファイル選択" },
    "선택된 파일 없음": { ko: "선택된 파일 없음", en: "No file chosen", jp: "選択されていません" },
    "볼트 잠금": { ko: "볼트 잠금", en: "Lock Vault", jp: "ボールトをロック" },
    "마스터 비밀번호": { ko: "마스터 비밀번호", en: "Master Password", jp: "マスターパスワード" },
    "마스터 비밀번호 확인": { ko: "마스터 비밀번호 확인", en: "Confirm Master Password", jp: "マスターパスワード確認" },
    "비밀번호 입력": { ko: "비밀번호 입력", en: "Enter password", jp: "パスワードを入力" },
    "비밀번호 다시 입력": { ko: "비밀번호 다시 입력", en: "Confirm password", jp: "パスワードを再入力" },
    "잠금 해제": { ko: "잠금 해제", en: "Unlock Vault", jp: "ロック解除" },
    "비밀번호 설정": { ko: "비밀번호 설정", en: "Set Password", jp: "パスワード設定" },
    "마스터 비밀번호 변경": { ko: "마스터 비밀번호 변경", en: "Change Master Password", jp: "マスターパスワード変更" },
    "현재 비밀번호": { ko: "현재 비밀번호", en: "Current Password", jp: "現在のパスワード" },
    "새 비밀번호": { ko: "새 비밀번호", en: "New Password", jp: "新しいパスワード" },
    "새 비밀번호 확인": { ko: "새 비밀번호 확인", en: "Confirm New Password", jp: "新しいパスワード確認" },
    "비밀번호 변경": { ko: "비밀번호 변경", en: "Change Password", jp: "パスワード変更" },
    "현재 비밀번호가 올바르지 않습니다.": { ko: "현재 비밀번호가 올바르지 않습니다", en: "Current password is incorrect", jp: "現在のパスワードが正しくありません" },
    "[VAULT_REKEYED] 마스터 비밀번호 변경 완료": { ko: "마스터 비밀번호 변경 완료", en: "Master password changed", jp: "マスターパスワードを変更しました" },
    "마스터 비밀번호 설정 및 암호화": { ko: "비밀번호 설정 및 암호화", en: "Set Password & Encrypt", jp: "パスワード設定・暗号化" },
    "마스터 비밀번호를 입력하여 암호화된 볼트를 잠금 해제하세요.": { ko: "마스터 비밀번호를 입력하여 암호화된 볼트를 잠금 해제하세요", en: "Enter your master password to unlock the AES-256-GCM encrypted vault", jp: "マスターパスワードを入力して暗号化ボールトのロックを解除してください" },
    "지갑 DB와 노드 비밀번호를 AES-256-GCM으로 암호화할 마스터 비밀번호를 설정하세요.": { ko: "지갑 DB와 노드 비밀번호를 AES-256-GCM으로 암호화할 마스터 비밀번호를 설정하세요", en: "Set a master password to encrypt the wallet database and node RPC credentials with AES-256-GCM", jp: "ウォレットDBとノードRPCパスワードをAES-256-GCMで暗号化するマスターパスワードを設定してください" },
    "마스터 비밀번호는 4자 이상이어야 합니다.": { ko: "마스터 비밀번호는 4자 이상이어야 합니다", en: "Master password must be at least 4 characters", jp: "マスターパスワードは4文字以上で入力してください" },
    "비밀번호 확인이 일치하지 않습니다.": { ko: "비밀번호 확인이 일치하지 않습니다", en: "Passwords do not match", jp: "確認用パスワードが一致しません" },
    "마스터 비밀번호가 올바르지 않습니다.": { ko: "마스터 비밀번호가 올바르지 않습니다", en: "Incorrect master password", jp: "マスターパスワードが正しくありません" },
    "[VAULT_UNLOCKED] 볼트 잠금 해제 완료": { ko: "볼트 잠금 해제 완료", en: "Vault unlocked", jp: "ボールトのロックを解除しました" },
    "[VAULT_LOCKED] 볼트가 잠겼습니다": { ko: "볼트가 잠겼습니다", en: "Vault locked", jp: "ボールトをロックしました" }
  };

  // Dynamic Regex Pattern Rules for interpolated strings
  const I18N_PATTERNS = [
    {
      re: /^보통:\s*(.+)$/,
      ko: (m) => `보통: ${m[1]}`,
      en: (m) => `Normal: ${m[1]}`,
      jp: (m) => `標準: ${m[1]}`
    },
    {
      re: /^(느림|보통|빠름)\s+(.+\s*sat\/vB)$/,
      ko: (m) => `${m[1]} ${m[2]}`,
      en: (m) => `${{ "느림": "Slow", "보통": "Normal", "빠름": "Fast" }[m[1]]} ${m[2]}`,
      jp: (m) => `${{ "느림": "低速", "보통": "標準", "빠름": "高速" }[m[1]]} ${m[2]}`
    },
    {
      re: /^스캔 중\s+(.+)$/,
      ko: (m) => `스캔 중 ${m[1]}`,
      en: (m) => `Scanning ${m[1]}`,
      jp: (m) => `スキャン中 ${m[1]}`
    },
    {
      re: /^(\d+)개$/,
      ko: (m) => `${m[1]}`,
      en: (m) => `${m[1]}`,
      jp: (m) => `${m[1]}`
    },
    {
      re: /^(\d+)건$/,
      ko: (m) => `${m[1]}`,
      en: (m) => `${m[1]}`,
      jp: (m) => `${m[1]}`
    },
    {
      re: /^순번\s+(#[\d-]+)(?:\s*\((.+)\))?$/,
      ko: (m) => `순번 ${m[1]}`,
      en: (m) => `Index ${m[1]}`,
      jp: (m) => `番号 ${m[1]}`
    },
    {
      re: /^(입금|거스름돈)\s+(#[\d-]+)$/,
      ko: (m) => `${m[1]} ${m[2]}`,
      en: (m) => `${m[1] === "거스름돈" ? "Change" : "Receive"} ${m[2]}`,
      jp: (m) => `${m[1] === "거스름돈" ? "お釣り" : "受取"} ${m[2]}`
    },
    {
      re: /^선택됨:\s*(\d+)개\s*\((.+)\)$/,
      ko: (m) => `선택 ${m[1]} · ${m[2]}`,
      en: (m) => `Selected ${m[1]} · ${m[2]}`,
      jp: (m) => `選択 ${m[1]} · ${m[2]}`
    },
    {
      re: /^수동 선택:\s*(\d+)개\s*\((.+)\)$/,
      ko: (m) => `선택 ${m[1]} · ${m[2]}`,
      en: (m) => `Selected ${m[1]} · ${m[2]}`,
      jp: (m) => `選択 ${m[1]} · ${m[2]}`
    },
    {
      re: /^선택된 UTXO\s*(\d+)개\s*·\s*총합\s*(.+)$/,
      ko: (m) => `선택 UTXO ${m[1]} · 총합 ${m[2]}`,
      en: (m) => `Selected ${m[1]} UTXOs · Total ${m[2]}`,
      jp: (m) => `選択UTXO ${m[1]} · 合計 ${m[2]}`
    },
    {
      re: /^전체 거래 흐름 보기\s*\((\d+)건\)$/,
      ko: (m) => `전체 거래 흐름 · ${m[1]}`,
      en: (m) => `All Transaction Flows · ${m[1]}`,
      jp: (m) => `全取引フロー · ${m[1]}`
    },
    {
      re: /^UR 프레임\s*(\d+)\s*\/\s*(\d+)$/,
      ko: (m) => `UR ${m[1]} / ${m[2]}`,
      en: (m) => `UR ${m[1]} / ${m[2]}`,
      jp: (m) => `UR ${m[1]} / ${m[2]}`
    },
    {
      re: /^입력\s*\(INPUTS:\s*(\d+)개\)$/,
      ko: (m) => `입력 · ${m[1]}`,
      en: (m) => `INPUTS · ${m[1]}`,
      jp: (m) => `入力 · ${m[1]}`
    },
    {
      re: /^출력\s*\(OUTPUTS:\s*(\d+)개\)$/,
      ko: (m) => `출력 · ${m[1]}`,
      en: (m) => `OUTPUTS · ${m[1]}`,
      jp: (m) => `出力 · ${m[1]}`
    },
    {
      re: /^서명자\s*#(\d+)$/,
      ko: (m) => `서명자 #${m[1]}`,
      en: (m) => `Signer #${m[1]}`,
      jp: (m) => `署名者 #${m[1]}`
    },
    {
      re: /^카메라\s*#(\d+)$/,
      ko: (m) => `카메라 #${m[1]}`,
      en: (m) => `Camera #${m[1]}`,
      jp: (m) => `カメラ #${m[1]}`
    },
    {
      re: /^(\d+)회 컨펌\s*\((.+)\)$/,
      ko: (m) => `${m[1]} 컨펌 · ${m[2]}`,
      en: (m) => `${m[1]} confs · ${m[2]}`,
      jp: (m) => `${m[1]} 承認 · ${m[2]}`
    },
    {
      re: /^(\d+)회\s*\(블록\s*(#[0-9,]+)\)$/,
      ko: (m) => `${m[1]} 컨펌 · ${m[2]}`,
      en: (m) => `${m[1]} confs · ${m[2]}`,
      jp: (m) => `${m[1]} 承認 · ${m[2]}`
    },
    {
      re: /^수수료\s+(.+?)\s*\((.+?)\s*sat\/vB,\s*(.+?)\s*vB\)$/,
      ko: (m) => `수수료 ${m[1]} · ${m[2]} sat/vB · ${m[3]} vB`,
      en: (m) => `Fee ${m[1]} · ${m[2]} sat/vB · ${m[3]} vB`,
      jp: (m) => `手数料 ${m[1]} · ${m[2]} sat/vB · ${m[3]} vB`
    },
    {
      re: /^최종 네트워크 수수료\s*\((.+?)\s*vB\s*\/\s*(.+?)\s*sat\/vB\):$/,
      ko: (m) => `네트워크 수수료 · ${m[1]} vB · ${m[2]} sat/vB`,
      en: (m) => `Network Fee · ${m[1]} vB · ${m[2]} sat/vB`,
      jp: (m) => `ネットワーク手数料 · ${m[1]} vB · ${m[2]} sat/vB`
    },
    {
      re: /^(\d+)\s*\/\s*(\d+)\s*서명 완료.*$/,
      ko: (m) => `서명 ${m[1]} / ${m[2]} 완료`,
      en: (m) => `Signed ${m[1]} / ${m[2]}`,
      jp: (m) => `署名 ${m[1]} / ${m[2]} 完了`
    },
    {
      re: /^서명 검증 완료\s*\((\d+)\/(\d+)\s*서명\)\s*—\s*TXID:\s*(.+)$/,
      ko: (m) => `서명 검증 ${m[1]}/${m[2]} · TXID: ${m[3]}`,
      en: (m) => `Verified ${m[1]}/${m[2]} · TXID: ${m[3]}`,
      jp: (m) => `署名検証 ${m[1]}/${m[2]} · TXID: ${m[3]}`
    },
    {
      re: /^자동 판별됨:\s*(.+)$/,
      ko: (m) => `자동 판별: ${m[1]}`,
      en: (m) => `Detected: ${m[1]}`,
      jp: (m) => `自動判別: ${m[1]}`
    },
    {
      re: /^대상 TXID:\s*(.+)$/,
      ko: (m) => `TXID: ${m[1]}`,
      en: (m) => `TXID: ${m[1]}`,
      jp: (m) => `TXID: ${m[1]}`
    },
    {
      re: /^\[SCANNING_BLOCKS\].*?([0-9.]+)%\s*완료.*$/,
      ko: (m) => `블록체인 스캔 중... ${m[1]}%`,
      en: (m) => `Scanning blockchain... ${m[1]}%`,
      jp: (m) => `ブロックチェーンスキャン中... ${m[1]}%`
    },
    {
      re: /^블록체인 스캔 진행 중\.\.\.\s*([0-9.]+)%$/,
      ko: (m) => `블록체인 스캔 중... ${m[1]}%`,
      en: (m) => `Scanning blockchain... ${m[1]}%`,
      jp: (m) => `ブロックチェーンスキャン中... ${m[1]}%`
    },
    {
      re: /^\[COPIED\]\s*(.+?)\s*복사 완료$/,
      ko: (m) => `복사 완료`,
      en: (m) => `Copied`,
      jp: (m) => `コピー完了`
    },
    {
      re: /^\[SYNC_OK\].*$/,
      ko: () => `동기화 완료`,
      en: () => `Node synced`,
      jp: () => `同期完了`
    },
    {
      re: /^\[NET\]\s*([A-Za-z0-9_]+)\s*모드 전환\s*\((?:[A-Za-z0-9_]+:\s*)?(.+)\)$/,
      ko: (m) => `네트워크: ${m[1]} (${m[2]})`,
      en: (m) => `Network: ${m[1]} (${m[2]})`,
      jp: (m) => `ネットワーク: ${m[1]} (${m[2]})`
    },
    {
      re: /^(.+)\s*\[MFP 미포함\]$/,
      ko: (m) => `${m[1]}`,
      en: (m) => `${m[1]}`,
      jp: (m) => `${m[1]}`
    },
    {
      re: /^\[NEW_ADDRESS\].*$/,
      ko: () => `새 미사용 주소 발급 완료`,
      en: () => `New unused address issued`,
      jp: () => `新規アドレス発行完了`
    },
    {
      re: /^\[UTXO_UPDATED\].*$/,
      ko: () => `UTXO 메타데이터 저장 완료`,
      en: () => `UTXO metadata saved`,
      jp: () => `UTXOメタデータ保存完了`
    },
    {
      re: /^\[PROPAGATED\].*$/,
      ko: () => `거래 라벨 저장 완료`,
      en: () => `Transaction label saved`,
      jp: () => `取引ラベル保存完了`
    },
    {
      re: /^\[PSBT_CREATED\].*$/,
      ko: () => `미서명 PSBT 생성 완료`,
      en: () => `Unsigned PSBT created`,
      jp: () => `未署名PSBT作成完了`
    },
    {
      re: /^\[BROADCAST_SUCCESS\]\s*브로드캐스트 성공!\s*TXID:\s*(.+)$/,
      ko: (m) => `브로드캐스트 완료 · TXID: ${m[1]}`,
      en: (m) => `Broadcast complete · TXID: ${m[1]}`,
      jp: (m) => `送信完了 · TXID: ${m[1]}`
    },
    {
      re: /^\[BROADCAST_SUCCESS\].*$/,
      ko: () => `트랜잭션 브로드캐스트 완료`,
      en: () => `Transaction broadcast complete`,
      jp: () => `トランザクション送信完了`
    },
    {
      re: /^\[VAULT_ATTACHED\]\s*기존 노드 지갑\s*'(.+)'\s*즉시 연결 완료$/,
      ko: (m) => `기존 노드 지갑 '${m[1]}' 즉시 연결 완료`,
      en: (m) => `Attached existing node vault '${m[1]}'`,
      jp: (m) => `既存ノードウォレット '${m[1]}' に即時接続完了`
    },
    {
      re: /^\[VAULT_CREATED\]\s*워치온리 지갑\s*'(.+)'\s*등록 완료$/,
      ko: (m) => `'${m[1]}' 지갑 등록 완료`,
      en: (m) => `Vault '${m[1]}' registered`,
      jp: (m) => `'${m[1]}' ウォレット登録完了`
    },
    {
      re: /^\[DELETED\]\s*'(.+)'\s*지갑 삭제 완료$/,
      ko: (m) => `'${m[1]}' 이 PC에서 삭제 완료`,
      en: (m) => `Vault '${m[1]}' removed from this PC`,
      jp: (m) => `'${m[1]}' をこのPCから削除完了`
    },
    {
      re: /^\[RESCAN_STARTED\]\s*블록\s*(#[0-9,]+)부터 재스캔을 시작했습니다\.$/,
      ko: (m) => `블록 ${m[1]}부터 재스캔 시작`,
      en: (m) => `Rescan started from block ${m[1]}`,
      jp: (m) => `ブロック ${m[1]} から再スキャン開始`
    },
    {
      re: /^\[TRACE_BACKWARD\]\s*과거 트랜잭션\((.+)\)\s*역추적 중\.\.\.$/,
      ko: (m) => `이전 트랜잭션 ${m[1]} 역추적 중...`,
      en: (m) => `Tracing parent TX ${m[1]}...`,
      jp: (m) => `親トランザクション ${m[1]} を追跡中...`
    },
    {
      re: /^\[TRACE_COMPLETE\]\s*이후 소비 트랜잭션\((.+)\)이 오른쪽으로 확장되었습니다\.$/,
      ko: (m) => `이후 소비 트랜잭션 ${m[1]} 추적 완료`,
      en: (m) => `Forward spend TX ${m[1]} traced`,
      jp: (m) => `消費トランザクション ${m[1]} 追跡完了`
    },
    {
      re: /^현재\s*(\d+)\/(\d+)\s*서명 완료\..*$/,
      ko: (m) => `서명 ${m[1]}/${m[2]} 완료 · 추가 서명 필요`,
      en: (m) => `Signed ${m[1]}/${m[2]} · Add next signer PSBT`,
      jp: (m) => `署名 ${m[1]}/${m[2]} 完了 · 追加署名が必要`
    },
    {
      re: /^트랜잭션 상세 데이터를 디코딩하는 중\.\.\.\s*\((.+)\)$/,
      ko: (m) => `트랜잭션 디코딩 중... ${m[1]}`,
      en: (m) => `Decoding transaction... ${m[1]}`,
      jp: (m) => `トランザクション解析中... ${m[1]}`
    },
    {
      re: /^→\s*(거스름돈|입금)(\s*#\d+)?\s*\((.+)\)$/,
      ko: (m) => `→ ${m[1]}${m[2] || ""} · ${m[3]}`,
      en: (m) => `→ ${m[1] === "거스름돈" ? "Change" : "Receive"}${m[2] || ""} · ${m[3]}`,
      jp: (m) => `→ ${m[1] === "거스름돈" ? "お釣り" : "受取"}${m[2] || ""} · ${m[3]}`
    },
    {
      re: /^·\s*외부 출금\s+(.+)$/,
      ko: (m) => ` · 외부 출금 ${m[1]}`,
      en: (m) => ` · External ${m[1]}`,
      jp: (m) => ` · 外部出金 ${m[1]}`
    },
    {
      re: /^송금\s+(.+?)\s*·$/,
      ko: (m) => `송금 ${m[1]} · `,
      en: (m) => `Sent ${m[1]} · `,
      jp: (m) => `送金 ${m[1]} · `
    },
    {
      re: /^이동\s+(.+?)\s*·$/,
      ko: (m) => `이동 ${m[1]} · `,
      en: (m) => `Moved ${m[1]} · `,
      jp: (m) => `移動 ${m[1]} · `
    },
    {
      re: /^수수료\s+(.+\s*(?:BTC|sats))$/,
      ko: (m) => `수수료 ${m[1]}`,
      en: (m) => `Fee ${m[1]}`,
      jp: (m) => `手数料 ${m[1]}`
    },
    {
      re: /^INPUTS\s*\(VIN:\s*(\d+)개\s*\/\s*합계\s*(.+)\)$/,
      ko: (m) => `INPUTS · ${m[1]} · ${m[2]}`,
      en: (m) => `INPUTS · ${m[1]} · ${m[2]}`,
      jp: (m) => `入力 · ${m[1]} · ${m[2]}`
    },
    {
      re: /^OUTPUTS\s*\(VOUT:\s*(\d+)개\s*\/\s*합계\s*(.+)\)$/,
      ko: (m) => `OUTPUTS · ${m[1]} · ${m[2]}`,
      en: (m) => `OUTPUTS · ${m[1]} · ${m[2]}`,
      jp: (m) => `出力 · ${m[1]} · ${m[2]}`
    },
    {
      re: /^상속 계보:\s*(.+)$/,
      ko: (m) => `상속 출처: ${m[1]}`,
      en: (m) => `Inherited from: ${m[1]}`,
      jp: (m) => `継承元: ${m[1]}`
    },
    {
      re: /^블록\s*(#[0-9,]+)$/,
      ko: (m) => `블록 ${m[1]}`,
      en: (m) => `Block ${m[1]}`,
      jp: (m) => `ブロック ${m[1]}`
    },
    {
      re: /^(\d+)회\s*\((.+)\)$/,
      ko: (m) => `${m[1]} 컨펌 · ${m[2]}`,
      en: (m) => `${m[1]} confs · ${m[2]}`,
      jp: (m) => `${m[1]} 承認 · ${m[2]}`
    },
    {
      re: /^\[경고\]\s*WARNING:\s*서로 다른 출처\((.+?)\)의 UTXO가 병합되어.*$/,
      ko: (m) => `자금 혼합 경고: 서로 다른 출처 태그 ${m[1]} 병합`,
      en: (m) => `Privacy Warning: Mixing different source tags ${m[1]}`,
      jp: (m) => `資金混合警告: 異なるソースタグ ${m[1]} の結合`
    },
    {
      re: /^스캔 오류:\s*(.+)$/,
      ko: (m) => `스캔 오류: ${m[1]}`,
      en: (m) => `Scan error: ${m[1]}`,
      jp: (m) => `スキャンエラー: ${m[1]}`
    },
    {
      re: /^API 오류\s*\((.+)\)$/,
      ko: (m) => `API 오류 ${m[1]}`,
      en: (m) => `API Error ${m[1]}`,
      jp: (m) => `APIエラー ${m[1]}`
    },
    {
      re: /^'(.+)'\s*블록체인 재스캔 시작 블록 높이를 입력하세요\.[\s\S]*$/,
      ko: (m) => `'${m[1]}' 재스캔 시작 블록 번호 입력 · 0 입력 시 전체 스캔:`,
      en: (m) => `Enter rescan start block height for '${m[1]}' · 0 for genesis:`,
      jp: (m) => `'${m[1]}' の再スキャン開始ブロック高を入力 · 0で全スキャン:`
    },
    {
      re: /^정말로\s*'(.+)'\s*지갑을 이 PC에서 삭제하시겠습니까\?[\s\S]*$/,
      ko: (m) => `'${m[1]}' 지갑을 이 PC에서 삭제하시겠습니까?\n(로컬 메타데이터만 삭제되며 노드 지갑과 다른 PC에는 영향이 없습니다.)`,
      en: (m) => `Remove vault '${m[1]}' from this PC?\n(Deletes local metadata only; node wallet and other PCs are unaffected.)`,
      jp: (m) => `'${m[1]}' をこのPCから削除しますか？\n(ローカルデータのみ削除され、ノードや他のPCには影響しません。)`
    },
    {
      re: /^정말로\s*'(.+)'\s*지갑을 삭제하시겠습니까\?[\s\S]*$/,
      ko: (m) => `'${m[1]}' 지갑을 삭제하시겠습니까?`,
      en: (m) => `Delete vault '${m[1]}'?`,
      jp: (m) => `'${m[1]}' ウォレットを削除しますか？`
    },
    {
      re: /^송금\s+(.+?)$/,
      ko: (m) => `송금 ${m[1]}`,
      en: (m) => `Sent ${m[1]}`,
      jp: (m) => `送金 ${m[1]}`
    },
    {
      re: /^이동\s+(.+?)$/,
      ko: (m) => `이동 ${m[1]}`,
      en: (m) => `Moved ${m[1]}`,
      jp: (m) => `移動 ${m[1]}`
    },
    {
      re: /^수수료\s+([0-9.]+\s*(?:BTC|sats))$/,
      ko: (m) => `수수료 ${m[1]}`,
      en: (m) => `Fee ${m[1]}`,
      jp: (m) => `手数料 ${m[1]}`
    },
    {
      re: /^기존\s+(.+?)\s*→\s*인상\s+(.+?)\s*\((.+)\)$/,
      ko: (m) => `기존 ${m[1]} → 인상 ${m[2]} · ${m[3]}`,
      en: (m) => `Old ${m[1]} → New ${m[2]} · ${m[3]}`,
      jp: (m) => `旧 ${m[1]} → 新 ${m[2]} · ${m[3]}`
    },
    {
      re: /^예상 결과:\s*각\s*(.+?)\s*×\s*(\d+)개\s*\(예상 수수료 약\s*(.+?)\)$/,
      ko: (m) => `예상: ${m[1]} × ${m[2]} · 수수료 약 ${m[3]}`,
      en: (m) => `Est: ${m[1]} × ${m[2]} · Fee ~${m[3]}`,
      jp: (m) => `予想: ${m[1]} × ${m[2]} · 手数料 約${m[3]}`
    },
    {
      re: /^지정 합계:\s*(.+?)\s*·\s*거스름돈 UTXO:\s*약\s*(.+?)\s*\(예상 수수료 약\s*(.+?)\)$/,
      ko: (m) => `합계 ${m[1]} · 거스름돈 약 ${m[2]} · 수수료 약 ${m[3]}`,
      en: (m) => `Sum ${m[1]} · Change ~${m[2]} · Fee ~${m[3]}`,
      jp: (m) => `合計 ${m[1]} · お釣り 約${m[2]} · 手数料 約${m[3]}`
    },
    {
      re: /^\[경고\]\s*지정 합계가 선택된 총액보다\s*(.+?)\s*초과했습니다\.$/,
      ko: (m) => `합계가 선택 총액보다 ${m[1]} 초과됨`,
      en: (m) => `Total exceeds selected UTXOs by ${m[1]}`,
      jp: (m) => `合計が選択総額を ${m[1]} 超過しています`
    },
    {
      re: /^\[경고:\s*자금 혼합 오염\].*?\((.+?)\).*$/,
      ko: (m) => `자금 혼합 경고: 서로 다른 출처 태그 ${m[1]} 병합`,
      en: (m) => `Privacy Warning: Mixing different source tags ${m[1]}`,
      jp: (m) => `資金混合警告: 異なるソースタグ ${m[1]} の結合`
    },
    {
      re: /^서명자\s*#(\d+)\s*하드월렛 QR을 카메라에 비춰주세요$/,
      ko: (m) => `서명자 #${m[1]} QR을 카메라에 비춰주세요`,
      en: (m) => `Point camera at Signer #${m[1]} QR`,
      jp: (m) => `署名者 #${m[1]} のQRをカメラに向けてください`
    },
    {
      re: /^(?:서명자\s*#(\d+)\s*)?애니메이션 (?:UR|QR) 수집 중:\s*(.+)$/,
      ko: (m) => `UR 수집 중: ${m[2].replace(/\s*프레임/g, "")}`,
      en: (m) => `Collecting UR frames: ${m[2].replace(/\s*프레임/g, "")}`,
      jp: (m) => `URフレーム収集中: ${m[2].replace(/\s*프레임/g, "")}`
    },
    {
      re: /^\[경고\]\s*(.+)$/,
      ko: (m) => `경고: ${m[1]}`,
      en: (m) => `Warning: ${m[1]}`,
      jp: (m) => `警告: ${m[1]}`
    },
    {
      re: /^웹캠 접근 실패:\s*(.+?)\s*—.*$/,
      ko: (m) => `웹캠 접근 실패: ${m[1]}`,
      en: (m) => `Camera error: ${m[1]}`,
      jp: (m) => `カメラエラー: ${m[1]}`
    },
    {
      re: /^(.+?)\s*실패:\s*(.+)$/,
      ko: (m) => `${m[1]} 실패: ${m[2]}`,
      en: (m) => `Error (${m[1]}): ${m[2]}`,
      jp: (m) => `エラー (${m[1]}): ${m[2]}`
    }
  ];

  let currentLang = localStorage.getItem("brc_lang") || "ko";
  if (!["ko", "en", "jp"].includes(currentLang)) {
    currentLang = "ko";
  }

  function translateString(raw, lang) {
    if (!raw) return raw;
    const trimmed = raw.trim();
    if (!trimmed) return raw;

    const exact = I18N_EXACT[trimmed];
    if (exact && exact[lang] !== undefined) {
      return raw.replace(trimmed, exact[lang]);
    }

    for (const rule of I18N_PATTERNS) {
      const m = trimmed.match(rule.re);
      if (m && rule[lang]) {
        return raw.replace(trimmed, rule[lang](m));
      }
    }

    // Substring replacements for composite labels (e.g., fee rate labels with child spans)
    if (trimmed === "수수료율 (" || trimmed === "새 수수료율 (") {
      const isNew = trimmed.startsWith("새");
      if (lang === "ko") return isNew ? "새 수수료율 · " : "수수료율 · ";
      if (lang === "en") return isNew ? "New Fee Rate · " : "Fee Rate · ";
      if (lang === "jp") return isNew ? "新手数料率 · " : "手数料率 · ";
    }
    if (trimmed === "sat/vB)") {
      return " sat/vB";
    }

    // Fallback token replacement if any Korean remains in EN or JP
    if (lang !== "ko" && /[가-힣]/.test(raw)) {
      const tokenMap = lang === "en"
        ? [
            ["네이티브 세그윗 (BIP84)", "Native SegWit · BIP84"],
            ["탭루트 (BIP86)", "Taproot · BIP86"],
            ["네스티드 세그윗 (BIP49)", "Nested SegWit · BIP49"],
            ["레거시 (BIP44)", "Legacy · BIP44"],
            ["다중서명 - 네이티브 세그윗 (BIP48 P2WSH)", "Multisig · Native SegWit"],
            ["다중서명 - 네스티드 세그윗 (BIP48 P2SH-P2WSH)", "Multisig · Nested SegWit"],
            ["다중서명 - 레거시 (P2SH)", "Multisig · Legacy"],
            ["외부 출금", "External"],
            ["거스름돈", "Change"],
            ["수수료", "Fee"],
            ["송금", "Sent"],
            ["이동", "Moved"],
            ["입금", "Receive"],
            ["출금", "Send"],
            ["내부", "Self"],
            ["블록", "Block"],
            ["컨펌", "confs"],
            ["미확정", "Unconfirmed"],
            ["사용됨", "Used"],
            ["미사용", "Unused"],
            ["동결", "Freeze"],
            ["해제", "Unfreeze"],
            ["복사", "Copy"],
            ["상세", "Detail"],
            ["삭제", "Delete"],
            ["완료", "Complete"],
            ["언로드", "Unloaded"],
            ["활성", "Active"],
            ["미포함", "None"],
            ["순번", "Index"],
            ["서명자", "Signer"],
            ["카메라", "Camera"]
          ]
        : [
            ["네이티브 세그윗 (BIP84)", "Native SegWit · BIP84"],
            ["탭루트 (BIP86)", "Taproot · BIP86"],
            ["네스티드 세그윗 (BIP49)", "Nested SegWit · BIP49"],
            ["레거시 (BIP44)", "Legacy · BIP44"],
            ["다중서명 - 네이티브 세그윗 (BIP48 P2WSH)", "マルチシグ · Native SegWit"],
            ["다중서명 - 네스티드 세그윗 (BIP48 P2SH-P2WSH)", "マルチシグ · Nested SegWit"],
            ["다중서명 - 레거시 (P2SH)", "マルチシグ · Legacy"],
            ["외부 출금", "外部出金"],
            ["거스름돈", "お釣り"],
            ["수수료", "手数料"],
            ["송금", "送金"],
            ["이동", "移動"],
            ["입금", "受取"],
            ["출금", "出金"],
            ["내부", "内部"],
            ["블록", "ブロック"],
            ["컨펌", "承認"],
            ["미확정", "未確定"],
            ["사용됨", "使用済"],
            ["미사용", "未使用"],
            ["동결", "凍結"],
            ["해제", "解除"],
            ["복사", "コピー"],
            ["상세", "詳細"],
            ["삭제", "削除"],
            ["완료", "完了"],
            ["언로드", "未ロード"],
            ["활성", "選択中"],
            ["미포함", "なし"],
            ["순번", "番号"],
            ["서명자", "署名者"],
            ["카메라", "カメラ"]
          ];
      let out = raw;
      for (const [k, v] of tokenMap) {
        if (out.includes(k)) out = out.split(k).join(v);
      }
      return out;
    }

    return raw;
  }

  let isApplying = false;

  function applyI18nToNode(root) {
    if (!root || isApplying) return;
    isApplying = true;
    try {
      const lang = currentLang;

      // 1. Disable browser autofill history on all inputs & translate placeholder/title
      const formEls = root.querySelectorAll ? root.querySelectorAll("input,textarea") : [];
      formEls.forEach((el) => {
        if (el.getAttribute("autocomplete") !== "off") {
          el.setAttribute("autocomplete", "off");
          el.setAttribute("autocorrect", "off");
          el.setAttribute("autocapitalize", "off");
          el.setAttribute("spellcheck", "false");
        }
      });
      const els = root.querySelectorAll ? root.querySelectorAll("[placeholder],[title]") : [];
      els.forEach((el) => {
        if (el.hasAttribute("placeholder")) {
          const curP = el.getAttribute("placeholder");
          if (!el.dataset.brcOrigPlaceholder || (curP !== el.dataset.brcLastPlaceholder)) {
            el.dataset.brcOrigPlaceholder = curP;
          }
          const nextP = translateString(el.dataset.brcOrigPlaceholder, lang);
          if (curP !== nextP) {
            el.setAttribute("placeholder", nextP);
          }
          el.dataset.brcLastPlaceholder = nextP;
        }
        if (el.hasAttribute("title")) {
          const curT = el.getAttribute("title");
          if (!el.dataset.brcOrigTitle || (curT !== el.dataset.brcLastTitle)) {
            el.dataset.brcOrigTitle = curT;
          }
          const nextT = translateString(el.dataset.brcOrigTitle, lang);
          if (curT !== nextT) {
            el.setAttribute("title", nextT);
          }
          el.dataset.brcLastTitle = nextT;
        }
      });

      // 2. Text nodes via TreeWalker
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
      let node;
      while ((node = walker.nextNode())) {
        const parentTag = node.parentNode && node.parentNode.tagName;
        if (parentTag === "SCRIPT" || parentTag === "STYLE" || parentTag === "TEXTAREA") continue;
        const val = node.nodeValue;
        if (!val || !val.trim()) continue;

        if (node.__brcOrig === undefined || val !== node.__brcLast) {
          node.__brcOrig = val;
        }
        const nextVal = translateString(node.__brcOrig, lang);
        if (val !== nextVal) {
          node.nodeValue = nextVal;
        }
        node.__brcLast = nextVal;
      }
    } finally {
      isApplying = false;
    }
  }

  function updateLangButtons() {
    document.querySelectorAll("#lang-mode-switch .lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.lang === currentLang);
    });
  }

  window.t = function (str) {
    return translateString(String(str ?? ""), currentLang);
  };

  if (typeof window.prompt === "function") {
    const origPrompt = window.prompt.bind(window);
    window.prompt = function (msg, def) {
      return origPrompt(window.t(msg), def);
    };
  }
  if (typeof window.confirm === "function") {
    const origConfirm = window.confirm.bind(window);
    window.confirm = function (msg) {
      return origConfirm(window.t(msg));
    };
  }

  window.getLanguage = function () {
    return currentLang;
  };

  window.setLanguage = function (lang) {
    if (!["ko", "en", "jp"].includes(lang)) return;
    currentLang = lang;
    localStorage.setItem("brc_lang", lang);
    updateLangButtons();
    applyI18nToNode(document.body);
  };

  window.applyI18n = function (root) {
    applyI18nToNode(root || document.body);
  };

  document.addEventListener("DOMContentLoaded", () => {
    updateLangButtons();
    document.querySelectorAll("#lang-mode-switch .lang-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        window.setLanguage(btn.dataset.lang);
      });
    });
    applyI18nToNode(document.body);

    const pendingNodes = new Set();
    let rafId = 0;
    const flushI18nQueue = () => {
      rafId = 0;
      if (isApplying || pendingNodes.size === 0) {
        pendingNodes.clear();
        return;
      }
      if (pendingNodes.size > 12 || pendingNodes.has(document.body)) {
        pendingNodes.clear();
        applyI18nToNode(document.body);
        return;
      }
      const list = Array.from(pendingNodes);
      pendingNodes.clear();
      list.forEach((n) => {
        if (document.body.contains(n)) applyI18nToNode(n);
      });
    };
    const observer = new MutationObserver((mutations) => {
      if (isApplying) return;
      for (let i = 0; i < mutations.length; i++) {
        const m = mutations[i];
        if (m.type === "childList") {
          for (let j = 0; j < m.addedNodes.length; j++) {
            pendingNodes.add(m.addedNodes[j]);
          }
        } else if (m.target) {
          pendingNodes.add(m.target);
        }
      }
      if (!rafId && pendingNodes.size > 0) {
        rafId = requestAnimationFrame(flushI18nQueue);
      }
    });
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: ["placeholder", "title"],
    });
  });
})();
