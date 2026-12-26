"""統計工具介面的英文對照（2026-12-09）。改完執行 python tools/gen_ui_i18n.py 產生 proto/data/ui_i18n.json。

頁面原文（proto/report.py 的 PAGE）是繁中。翻譯分兩步：
1. PHRASES：原文片段（含 ${...}）整段換掉。中英文語序不同、句子被 ${} 切開的地方用這個。
2. SEGS：剩下的每一段中文（不含引號、<>、${} 的連續文字）逐段查表。
SV：工具程式（Python）傳來的文字（狀態、錯誤）；SV_RE 是有變數的（正規表示式，$1 帶入，會再翻一次）。
PY：狀態視窗、系統匣選單、通知等 Python 端的文字。
"""

PHRASES = [
    (r"`初始 3 詞條（${init3}/${A.length}）`", r"`Initial 3 substats (${init3}/${A.length})`"),
    (r"`+${r.level_from}→+${r.level_to}（${(r.payload.steps || []).length} 門檻）`", r"`+${r.level_from}→+${r.level_to} (${(r.payload.steps || []).length} steps)`"),
    (r"・保底 ${r.payload.guarantee}・命中 ${r.payload.pair_hits}・", r" · guarantee ${r.payload.guarantee} · hits ${r.payload.pair_hits} · "),
    (r"""`${rs.length} 筆：正常 ${ok}${inf ? `・推算 ${inf}` : ''}${sus ? `・<span class="warn">可疑 ${sus}</span>` : ''}・可計入 ${rs.filter(counted).length}""",
     r"""`${rs.length} records: OK ${ok}${inf ? ` · inferred ${inf}` : ''}${sus ? ` · <span class="warn">suspicious ${sus}</span>` : ''} · countable ${rs.filter(counted).length}"""),
    (r"・最後確認 ${esc(a.last_seen)}・UID", r" · last seen ${esc(a.last_seen)} · UID"),
    (r"共 ${list.length} 件。", r" ${list.length} pieces."),
    (r"['artifacts','聖遺物']", r"['artifacts','Artifacts']"),
    (r"`獲得列表點開（${seen}/${n} 件，${D.length} 批）`", r"`Reward lists opened (${seen}/${n} pieces, ${D.length} lists)`"),
    (r"""`<div class="evb">選 ${(p.pair || []).map(s => STAT[s]).join('＋')}・保底 ${p.guarantee}・選中命中 ${p.pair_hits}・啟聖之塵 ${p.dust ?? '?'}・選擇 ${keptTxt(p)}""",
     r"""`<div class="evb">Chosen ${(p.pair || []).map(s => STAT[s]).join(' + ')} · guarantee ${p.guarantee} · hits on chosen ${p.pair_hits} · Sanctifying Essence ${p.dust ?? '?'} · choice: ${keptTxt(p)}"""),
    (r"・初始 ${a.init_subs || '?'} 詞${a.elixir", r" · ${a.init_subs || '?'} initial substats${a.elixir"),
    (r"・首次 ${esc(a.first_seen)}・最後確認 ${esc(a.last_seen)}", r" · first seen ${esc(a.first_seen)} · last seen ${esc(a.last_seen)}"),
    (r"<h3>紀錄（${rs.length} 筆）</h3>", r"<h3>Records (${rs.length})</h3>"),
    (r"<h3>鎖頭（${locks.length} 次）</h3>", r"<h3>Lock changes (${locks.length})</h3>"),
    (r"<td>${p.init_subs || '?'} 詞</td>", r"<td>${p.init_subs || '?'} subs</td>"),
    (r"`符合 ${R.length} 筆`", r"`${R.length} matching`"),
    (r"紀錄 #${id} 為什麼不計入", r"Why record #${id} is not counted"),
    (r"紀錄 #${id} 的截圖", r"Screenshots of record #${id}"),
    (r"報錯：紀錄 #${id}", r"Report record #${id}"),
    (r"前後其他截圖（${more.length} 張）", r"Other screenshots around it (${more.length})"),
    (r"`每秒 ${e.fps.toFixed(0)} 幀`", r"`${e.fps.toFixed(0)} frames/s`"),
    (r"`排隊 ${e.queue} 件${e.queue >= 10 ? '（落後中）' : ''}・已完成 ${e.done} 件・累計 ${e.busy.toFixed(0)} 秒`",
     r"`${e.queue} queued${e.queue >= 10 ? ' (falling behind)' : ''} · ${e.done} done · ${e.busy.toFixed(0)} s total`"),
    (r"`詳情卡 ${c.card}・鎖頭變化 ${c.lock}・強化 ${c.enhance}・重塑 ${c.reshape}`",
     r"`Detail cards ${c.card} · lock changes ${c.lock} · enhance ${c.enhance} · reshape ${c.reshape}`"),
    (r"`開啟・本次已存 ${st.shot_count} 張（${st.shot_dir}）・最多保留 14 天、2 GB，較舊的自動刪除・紀錄旁的「截圖」可以對照讀出那筆的畫面` : '關閉'",
     r"`On · ${st.shot_count} saved this session (${st.shot_dir}) · kept up to 14 days / 2 GB, older ones are deleted automatically · press “Screenshots” next to a record to see the frames it was read from` : 'Off'"),
    (r"`下載新版 ${u.update.latest}… ${pct}%`", r"`Downloading ${u.update.latest}… ${pct}%`"),
    (r"`新版 ${u.update.latest} 已下載：立即更新`", r"`Version ${u.update.latest} downloaded: update now`"),
    (r"`更新失敗（${SV(g.error)}）：重試`", r"`Update failed (${SV(g.error)}): retry`"),
    (r"`有新版本 ${u.update.latest}：立即更新`", r"`New version ${u.update.latest}: update now`"),
    (r"`更新到 ${u.update.latest}？工具會先結束、換成新版再自動啟動（約 10～30 秒）。紀錄不受影響。`",
     r"`Update to ${u.update.latest}? The tool will quit, switch to the new version and start again (about 10–30 seconds). Your records are not affected.`"),
    (r"""`<p class="sub">帳號 ${esc(u.account)}・裝置 ${esc(u.device)}…・上次同步 ${esc(u.last_sync || '—')}${u.busy ? '・同步中…' : ''}</p>`""",
     r"""`<p class="sub">Account ${esc(u.account)} · device ${esc(u.device)}… · last sync ${esc(u.last_sync || '—')}${u.busy ? ' · syncing…' : ''}</p>`"""),
    (r"const unit = x.period_days === 7 ? '週' : '天';", r"const unit = x.period_days === 7 ? 'week' : 'day';"),
    (r"""`上傳中：第 ${x.seq} ${unit}（${esc(x.week_start)} ～ ${esc(x.week_end)}）<div class="sub">下次自動上傳：${esc(x.week_end)}</div>`""",
     r"""`Uploading: ${unit} ${x.seq} (${esc(x.week_start)} – ${esc(x.week_end)})<div class="sub">Next automatic upload: ${esc(x.week_end)}</div>`"""),
    (r"""`<span class="warn">將於 ${esc(x.stop_at)} 停止</span>（當${unit}照樣上傳）`""", r"""`<span class="warn">Stops at ${esc(x.stop_at)}</span> (the rest of this ${unit} is still uploaded)`"""),
    (r"本期 ${esc(pd.start)} ～ ${esc(pd.end)}：掉落 ${pd.drops} 件、沒點開 ${pd.missing} 件", r"This period ${esc(pd.start)} – ${esc(pd.end)}: ${pd.drops} drops, ${pd.missing} unopened"),
    (r"（${Math.round(100 * pd.missing / pd.drops)}%）", r" (${Math.round(100 * pd.missing / pd.drops)}%)"),
    (r"""<div class="sub">清單 ${x.weeks} 份</div>""", r"""<div class="sub">${x.weeks} daily lists</div>"""),
    (r"`選 ${(r.pair || []).map(p => STAT[p] || p).join('＋')}・保底 ${r.guarantee ?? '?'}・",
     r"`Chosen ${(r.pair || []).map(p => STAT[p] || p).join(' + ')} · guarantee ${r.guarantee ?? '?'} · "),
    (r"`UID ${esc(d.uid)} 已開啟上傳${d.on ? '' : '（已關閉，只剩關閉生效前的紀錄）'}。以下是<b>還沒送出、下次上傳會送出</b>的 ${d.count} 筆（已送出 ${d.sent} 筆）。${d.next ? `下次自動上傳：${esc(d.next)}（按「立即上傳」可以馬上送出）。` : ''}`",
     r"`Uploading is on for UID ${esc(d.uid)}${d.on ? '' : ' (turned off; only records from before that took effect remain)'}. Below are the ${d.count} records <b>not sent yet, which the next upload will send</b> (${d.sent} already sent).${d.next ? ` Next automatic upload: ${esc(d.next)} (press “Upload now” to send right away).` : ''}`"),
    (r"`UID ${esc(d.uid)} 還沒開啟上傳（註冊後會自動開啟）。<b>開啟後會上傳以下全部 ${d.count} 筆</b>（包括開啟前的紀錄；只有開啟上傳之後、狀態正常的紀錄會計入統計）。`",
     r"`Uploading is not on yet for UID ${esc(d.uid)} (it turns on automatically after you register). <b>Once on, all ${d.count} records below will be uploaded</b> (including earlier records; only OK records from after uploading was turned on count in the statistics).`"),
    (r".replace('Z', ' 時 UTC')", r".replace('Z', ':00 UTC')"),
    (r"""`<span class="tag">附 ${d.shots[r.rid].length} 張截圖</span>`""", r"""`<span class="tag">${d.shots[r.rid].length} screenshots attached</span>`"""),
    (r"<h3>會附上的截圖（${nShots} 張，送出前塗掉右下角 UID）</h3>", r"<h3>Screenshots to be attached (${nShots}; the UID in the bottom-right corner is blacked out before sending)</h3>"),
    (r"""alt="紀錄 ${esc(rid)} 的截圖"><span class="cap">紀錄 #${esc(rid)}</span>""", r"""alt="Screenshot of record ${esc(rid)}"><span class="cap">Record #${esc(rid)}</span>"""),
    (r"""<h2 style="margin-top:0">將上傳的資料：UID ${esc(d.uid)}</h2>""", r"""<h2 style="margin-top:0">Data to be uploaded: UID ${esc(d.uid)}</h2>"""),
    (r"`代號 ${esc(d.uid_sent)}（不上傳 UID）`", r"`alias ${esc(d.uid_sent)} (UID not uploaded)`"),
    (r"`・只顯示前 ${d.shown} 筆`", r"` · showing the first ${d.shown}`"),
    (r"`工具正在更新${RUN.updTo ? '到 ' + RUN.updTo + ' ' : ''}並重新啟動（約 10～30 秒），完成後這個頁面會自動重新連線，不用關掉。`",
     r"`The tool is updating${RUN.updTo ? ' to ' + RUN.updTo : ''} and restarting (about 10–30 seconds). This page reconnects automatically when it is done; no need to close it.`"),
    (r"`確認讓 sywdatalab.com 用短碼 ${code.toUpperCase()} 登入你的帳號？", r"`Let sywdatalab.com log in to your account with code ${code.toUpperCase()}?"),
    (r"`${DATA.sources.length} 個來源・${DATA.uids.length} 個 UID・資料時間 ${DATA.generated}`", r"`${DATA.sources.length} sources · ${DATA.uids.length} UIDs · data as of ${DATA.generated}`"),
    (r'''alt="截圖 ${esc(x.time)}"''', r'''alt="Screenshot ${esc(x.time)}"'''),
    (r"<dd>Claude、一個杯子</dd>", r"<dd>Claude, 一個杯子</dd>"),
    (r"<dd>天才沫大王、不要再吃了(悲、Prinnr</dd>", r"<dd>天才沫大王, 不要再吃了(悲, Prinnr</dd>"),
    (r"a.download = `將上傳_${d.uid}.json`", r"a.download = `upload_${d.uid}.json`"),
    (r"u === '全部' ? '全部 UID' : u", r"u === '全部' ? 'All UIDs' : u"),
    (r"""prompt(`移除 UID ${uid}？
這台電腦上這個 UID 的 ${n} 筆紀錄、聖遺物與對應的截圖會永久刪除，無法復原。
已上傳到伺服器的資料不受影響（要刪除請寫信）。之後再讀到這個 UID 時會重新開始記錄。

確定要移除的話，請輸入這個 UID：`)""",
     r"""prompt(`Remove UID ${uid}?
The ${n} records, artifacts and matching screenshots of this UID on this computer will be permanently deleted. This cannot be undone.
Data already uploaded to the server is not affected (email us to delete it). If this UID is read again later, recording starts over.

To confirm, type the UID:`)"""),
    (r""""Microsoft JhengHei", "PingFang TC", system-ui""", r"""system-ui, "Segoe UI", "Microsoft JhengHei\""""),
]

SEGS = {
    # 開機自動啟動（2026-12-19）
    '開機時自動啟動': 'Start with Windows', '開機自動啟動': 'Start with Windows',
    '開機自動啟動：開': 'Start with Windows: on', '開機自動啟動：關': 'Start with Windows: off',
    '登入 Windows 後在背景啟動工具（不會打開主畫面），玩原神前不用先手動開工具，也不會漏記。':
        'Starts the tool in the background when you sign in to Windows (the main page does not open), so you never have to start it before playing and nothing is missed.',
    '開機登入 Windows 後在背景自動啟動工具（不打開主畫面），玩原神時不用先手動開工具':
        'Start the tool in the background when you sign in to Windows (the main page does not open), so you do not have to start it before playing',
    '這個執行方式不支援（只有正式安裝的工具會設定）': 'Not available when run this way (only the installed tool sets it)',
    '開啟・登入 Windows 後在背景啟動': 'On · starts in the background when you sign in to Windows', '設定失敗：': 'Could not set: ',
    # 強化：詞條命中率（2026-12-16）
    '詞條命中率': 'Substat hit rate', '按每件聖遺物自己的詞條計算，理論上每條都是': 'counted per artifact on its own substats; in theory each one is',
    '每次升級（每 4 級一次，3 詞條解鎖第 4 條那次不算）會在這件的 4 條副詞條中選 1 條，這件有的每一條都算 1 次機會。命中率＝命中次數 ÷ 機會。':
        'Each roll (every 4 levels; the roll that unlocks the 4th substat of a 3-substat artifact is not counted) picks 1 of that artifact’s 4 substats, so each substat it has gets 1 chance. Hit rate = hits ÷ chances.',
    '不直接比命中次數，是因為有雙爆的聖遺物比較常被拿去強化，雙爆的命中次數自然最多。採用':
        'Raw hit counts are not compared because artifacts with both CRIT substats get enhanced more often, so CRIT naturally gets the most hits. Using',
    '筆強化（命中次數讀不到或對不上的不算）。': 'enhance records (records whose roll counts could not be read or do not add up are skipped).',
    '詞條': 'Substat', '命中率': 'Hit rate', '機會': 'Chances', '與 25% 差': 'vs 25%',
    # 標點（被 ${} 切開時單獨出現）
    '（': ' (', '）': ')', '、': ', ', '：': ': ', '；': '; ', '。': '. ', '，': ', ', '／': '/', '＋': ' + ', '～': '–', '？': '?',
    # 頂端列、標題
    '聖遺物本地紀錄': 'Artifact records', '聖遺物數據實驗室': 'Artifact Data Lab', '統計工具': 'Stats tool',
    '只在你自己正在登入 sywdatalab.com 時輸入網站上顯示的短碼。別人給你的短碼不要輸入，會讓對方登入你的帳號。':
        'Only enter the code shown on the website while you yourself are logging in to sywdatalab.com. Never enter a code someone else gives you: it would log them in to your account.',
    '短碼': 'Code', '網站登入': 'Website login', '確認': 'Confirm', '工作人員': 'Credits', '隱私政策': 'Privacy policy',
    '顯示已報錯': 'Show reported', '本地讀字': 'Local reader',
    # 篩選
    '種類': 'Kind', '全部': 'All', '取得': 'Obtained', '消耗': 'Consumed', '強化': 'Enhance', '重塑': 'Reshape', '查看': 'Viewed',
    '統計': 'Stats', '可計入': 'Countable', '不計入': 'Not counted', '工具狀態': 'Read status', '狀態': 'Status', '正常': 'OK', '可疑': 'Suspicious',
    '推算': 'Inferred', '不完整': 'Incomplete', '工具版本': 'Tool version', '語言': 'Language', '清除篩選': 'Clear filters', '清除': 'Clear', '關閉': 'Close',
    # 詞條、部位
    '生命值': 'HP', '攻擊力': 'ATK', '防禦力': 'DEF', '生命值%': 'HP%', '攻擊力%': 'ATK%', '防禦力%': 'DEF%', '元素精通': 'Elemental Mastery',
    '元素充能效率': 'Energy Recharge', '暴擊率': 'CRIT Rate', '暴擊傷害': 'CRIT DMG', '治療加成': 'Healing Bonus', '物理傷害': 'Physical DMG',
    '火傷': 'Pyro DMG', '水傷': 'Hydro DMG', '雷傷': 'Electro DMG', '冰傷': 'Cryo DMG', '風傷': 'Anemo DMG', '岩傷': 'Geo DMG', '草傷': 'Dendro DMG',
    '生之花': 'Flower', '死之羽': 'Plume', '時之沙': 'Sands', '空之杯': 'Goblet', '理之冠': 'Circlet',
    '維持原狀': 'Kept original', '採用結果': 'Took result', '未知': 'Unknown',
    '合成台消耗': 'Strongbox input', '合成台': 'Strongbox', '強化素材': 'Enhance fodder', '秘境': 'Domain', '祝聖之霜': 'Sanctifying Elixir', '祝聖': 'Elixir',
    '其他（活動等）': 'Other (events etc.)', '幽境危戰': 'Stygian Onslaught', '套裝與部位': 'Set and slot', '帳號': 'Account', '沒有符合篩選的聖遺物': 'No artifacts match the filters', '部位': 'Slot',
    '總覽': 'Overview', '倉庫': 'Inventory', '運作': 'Status', '報錯': 'Report', '上傳': 'Upload',
    '（待激活）': ' (inactive)', '點開看原因': 'Click to see why',
    '這是「查看」紀錄（在背包、詳情頁看到的聖遺物），只用來追蹤倉庫裡有哪些聖遺物，不是取得、強化、重塑或消耗事件。':
        'This is a “viewed” record (an artifact seen in the inventory or a detail page). It only tracks which artifacts you own; it is not an obtain, enhance, reshape or consume event.',
    '讀取可疑：強化前後的副詞條對不上（例如某條數值變少，或增加的次數和升級次數不符）。':
        'Suspicious read: the substats before and after enhancing do not match (e.g. a value went down, or the number of rolls does not match the levels gained).',
    '讀取可疑': 'Suspicious read', '工具推算的紀錄（沒有直接讀到畫面）。': 'Inferred by the tool (not read directly from the screen).',
    '讀取不完整。': 'Incomplete read.', '讀取不完整': 'Incomplete read', '工具判斷這筆不完整。': 'The tool marked this record as incomplete.',
    '（未讀到名稱）': '(name not read)',
    '這筆紀錄照樣會上傳（全部紀錄都會上傳），伺服器依同樣的規則不把它計入統計。':
        'This record is still uploaded (all records are), and the server applies the same rules and does not count it.',
    '「可計入」也只代表工具這邊沒問題：開啟上傳之後、連續上傳天數、掉落的漏記比例等條件由伺服器判斷，規則見「運作」分頁的上傳說明。':
        '“Countable” only means the tool found no problem. Whether uploading was on, consecutive upload days, the share of unopened drops and so on are judged by the server; see the upload notes on the “Status” tab.',
    '沒有紀錄': 'No records', '截圖': 'Screenshots', '查看讀出這筆紀錄的截圖': 'See the screenshots this record was read from',
    '已報錯': 'Reported', '・已送出': ' · sent', '撤回': 'Withdraw',
    # 總覽
    '五星取得': '5★ obtained', '強化事件': 'Enhance events', '逐門檻結果': 'Step results', '被消耗（去向）': 'Consumed', '可疑紀錄': 'Suspicious records',
    '取得來源與部位': 'Source and slot', '五星，含合成台產出': '5★, including Strongbox output', '來源': 'Source', '合計': 'Total',
    '主詞條': 'Main stat', '時之沙／空之杯／理之冠': 'Sands / Goblet / Circlet', '初始副詞條': 'Initial substats',
    '含待激活；比例＝出現在幾成的胚子上': 'incl. inactive; rate = share of pieces that have it', '副詞條': 'Substat', '次數': 'Count', '比例': 'Rate',
    '強化命中': 'Enhance rolls', '命中': 'Rolls',
    '樣本很少，數字只用來檢查資料是否合理，不代表機率。取得紀錄看過的都可上傳；沒點開的件數計入每 7 天結算的漏記比例。':
        'Small samples: these numbers are only for checking that the data looks sane, not probabilities. Every drop you opened can be uploaded; unopened drops count toward the missed-drop rate settled every 7 days.',
    # 倉庫
    '存在': 'Present', '已消耗': 'Consumed', '已封存': 'Archived', '不明': 'Unknown',
    '經歷': 'History', '收集情況': 'Records', '聖遺物': 'Artifact', '初始': 'Initial', '等級': 'Level', '目前副詞條': 'Current substats',
    '詞條分數': 'Roll score', '詳細數據': 'Details', '沒拍到取得': 'Obtain not captured', '套裝': 'Set', '上鎖': 'Locked', '未知套裝': 'Unknown set',
    '顯示已消耗與已封存': 'Show consumed and archived',
    '分數＝所選詞條的數值 ÷ 該詞條平均單次成長值，加總（待激活的不算）。點表頭排序，點任一件看詳細資料。':
        'Score = sum of each chosen substat’s value ÷ its average single-roll value (inactive substats excluded). Click a header to sort; click a piece for details.',
    '這個部位沒有紀錄': 'No records for this slot',
    # 單件
    '強化前': 'Before', '強化後': 'After', '逐門檻': 'Steps', '重塑前': 'Before', '重塑結果': 'Result', '・祝聖之霜': ' · Sanctifying Elixir',
    '主詞條未讀到': 'main stat not read', '・上鎖': ' · locked', '解鎖': 'Unlocked', '・未鎖': ' · unlocked', '可能檔位數': 'Possible tiers', '成長值': 'Growth',
    '成長值＝數值 ÷ 平均單次成長值（約等於「相當於幾次平均成長」）。可能檔位數＝數值能拆成幾個檔位相加（含初始那一次）。':
        'Growth = value ÷ average single-roll value (roughly “how many average rolls”). Possible tiers = how many tier values the value can be split into (including the initial roll).',
    '分析': 'Analysis', '成長值分布、與同部位／同主詞條的比較等，資料累積後放在這裡。':
        'Growth distributions and comparisons with the same slot / main stat will appear here once there is more data.',
    # 紀錄分頁
    '時間': 'Time', '類型': 'Type', '詳情卡紀錄：取得、查看。灰字＝待激活的第 4 條。': 'Detail-card records: obtained and viewed. Grey = the inactive 4th substat.',
    '被消耗的聖遺物：放進合成台、當強化素材時讀到的詳情卡。灰字＝待激活的第 4 條。':
        'Consumed artifacts: detail cards read when a piece was put into the Strongbox or used as enhance fodder. Grey = the inactive 4th substat.',
    '個門檻': ' steps', '圓圈數字＝該條累計命中次數；金色＝這次強化有增加的詞條。門檻＝逐步強化時每一步的結果。':
        'Circled number = total rolls on that substat; gold = substats that increased in this enhance. Steps = the result of each step when enhancing step by step.',
    '選擇的兩條': 'Chosen pair', '保底': 'Guarantee', '選中命中': 'Hits on chosen', '啟聖之塵': 'Sanctifying Essence', '選擇': 'Choice',
    # 截圖、報錯
    '讀到的內容': 'What was read', '對應的截圖': 'Matching screenshots', '讀取中…': 'Loading…', '這筆讀錯了，報錯': 'This was misread: report it',
    '這筆是舊紀錄，沒有記下是哪一張，列出紀錄時間前 15 秒內的卡片截圖。': 'This is an old record that did not store which screenshot it came from, so card screenshots from the 15 seconds before it are listed.',
    '點圖片可以在新分頁看原尺寸。': 'Click an image to open it full size in a new tab.',
    '找不到對應的截圖（可能已超過保留期限被刪除）。': 'No matching screenshots (they may have been deleted after the retention period).',
    '讀不到截圖清單。': 'Could not load the screenshot list.',
    '請在統計工具開著時，從工具的主畫面（http://127.0.0.1:8770/）報錯。': 'Please report from the tool’s main page (http://127.0.0.1:8770/) while the stats tool is running.',
    '哪裡讀錯了？請寫出正確的內容，例如「暴擊率應該是 3.9%，讀成 3.1%」。': 'What was misread? Write the correct values, e.g. “CRIT Rate should be 3.9%, read as 3.1%”.',
    '錯誤描述（必填）': 'Description (required)', '附上截圖（選填，最多 4 張）': 'Attach screenshots (optional, up to 4)',
    '報錯後，這筆紀錄會在本地隱藏、不計入本地統計，之後可以撤回。如果這筆已經上傳，報錯會一併送到伺服器等人工審核；附圖送出前會自動塗掉右下角的 UID。':
        'Once reported, the record is hidden locally and left out of local stats; you can withdraw the report later. If the record was already uploaded, the report is sent to the server for manual review; the UID in the bottom-right corner of attached images is blacked out before sending.',
    '送出報錯': 'Send report', '取消': 'Cancel',
    '這段時間沒有保留的截圖（要先在「運作」打開「保留截圖」才會有）。': 'No saved screenshots from this time (turn on “Keep screenshots” on the “Status” tab first).',
    '最多 4 張': 'Up to 4', '請填寫錯誤描述': 'Please describe the error', '工具沒有回應：': 'The tool did not respond: ',
    '請在統計工具開著時操作。': 'Please do this while the stats tool is running.',
    '撤回這筆報錯？紀錄會恢復顯示並計入統計；已送到伺服器的報錯也會一併撤回。': 'Withdraw this report? The record will be shown and counted again; a report already sent to the server is withdrawn too.',
    '只在你自己正在登入網站時確認。': 'Only confirm if you yourself are logging in to the website right now.',
    '已確認，網站那邊會自動登入。': 'Confirmed. The website will log in automatically.',
    '製作': 'Made by', '協助測試': 'Testing',
    '簡體中文': 'Simplified Chinese', '繁體中文': 'Traditional Chinese', '英文': 'English', '日文': 'Japanese', '韓文': 'Korean',
    '未記錄（0.5.14 以前）': 'Not recorded (before 0.5.14)', '全部 UID': 'All UIDs',
    # 運作
    '平常（找詳情卡、W/S 圖示）': 'Normal (looking for detail cards, W/S icons)', '強化／重塑頁': 'Enhance / reshape page', '強化結果（全速）': 'Enhance result (full speed)',
    '這份頁面是直接打開的檔案，看不到本地讀字的運作情況。': 'This page was opened as a file, so the live reader status is not available.',
    '怎麼開': 'How to open',
    '雙擊「聖遺物統計工具.exe」（0.5.15 以前是「啟動統計工具.bat」），工具會在背景執行並自動打開這個頁面（網址 http://127.0.0.1:8770/）。':
        'Double-click “聖遺物統計工具.exe” (“啟動統計工具.bat” before 0.5.15). The tool runs in the background and opens this page automatically (http://127.0.0.1:8770/).',
    '連線中…': 'Connecting…',
    '每張送去讀字的畫面都另存一份，檔名含秒數與種類，可以對照工作日誌檢查。有開啟上傳時，讀取不完整的紀錄會自動附上對應截圖（UID 已塗掉）。最多保留 14 天、總量 2 GB，較舊的自動刪除（報錯用到的截圖會保留）':
        'Saves a copy of every frame sent to the reader, named by time and kind, to check against the log. With uploading on, incomplete records automatically get their screenshots attached (UID blacked out). Kept up to 14 days / 2 GB in total; older ones are deleted automatically (screenshots used in reports are kept).',
    '開啟截圖資料夾': 'Open screenshot folder', '開啟日誌資料夾': 'Open log folder',
    '遊戲介面的語言決定用哪個辨識模型。自動判斷會依畫面上的文字（例如「获得／獲得」）切換': 'The game’s interface language decides which recognition model is used. Auto-detect switches based on text on screen (e.g. “获得／獲得”).',
    '遊戲介面語言': 'Game language', '結束工具': 'Quit tool', '上傳': 'Upload', '工作日誌': 'Log', '自動捲到最新': 'Auto-scroll',
    '結束工具？會先等背景讀字做完、把資料存好再關閉。': 'Quit the tool? It first waits for background reading to finish and saves your data.',
    '本地讀字：': 'Local reader: ', '本地讀字：工具未執行': 'Local reader: tool not running', '工具沒有在執行': 'The tool is not running',
    '請雙擊「聖遺物統計工具.exe」重新啟動': 'Double-click “聖遺物統計工具.exe” to start it again', '錯誤：': 'Error: ',
    '原神視窗': 'Genshin window', '引擎狀態': 'Engine', '（介面：': ' (screen: ', '檢查速度': 'Check rate', '背景讀字': 'Background reading',
    '介面語言': 'Game language', '（自動判斷）': ' (auto-detected)', '（手動設定）': ' (set manually)', '尚未讀到': 'Not read yet', '本次紀錄': 'This session',
    '保留截圖': 'Keep screenshots', '狀態視窗': 'Status window', '顯示中': 'Shown', '隱藏（在背景執行）': 'Hidden (running in the background)',
    '保留截圖：開': 'Keep screenshots: on', '保留截圖：關': 'Keep screenshots: off', '隱藏狀態視窗': 'Hide status window', '顯示狀態視窗': 'Show status window',
    '自動判斷': 'Auto-detect',
    # 上傳說明
    '開啟後，會把這個 UID 的全部紀錄上傳到 sywdatalab.com（包括開啟前的紀錄，以及讀取可疑、推算的紀錄，供除錯與審核），之後每天（上傳日結束時）自動上傳一次當天的紀錄；開啟後第一天結束前不會送出任何紀錄，可以先「預覽將上傳的資料」確認。按「立即上傳」可以馬上送出。':
        'When turned on, all records of this UID are uploaded to sywdatalab.com (including earlier records, and suspicious or inferred ones for debugging and review). Records are then uploaded once a day, when each upload day ends; nothing is sent before the first day ends, so you can check it first with “Preview upload”. Press “Upload now” to send right away.',
    '上傳的內容：UID（可選擇不上傳）、聖遺物數值、事件時間（只到小時）、工具版本、遊戲語言與解析度。':
        'What is uploaded: UID (optional), artifact values, event time (to the hour), tool version, game language and resolution.',
    'UID 不論是否上傳，都不會出現在任何公開的頁面或數據裡。': 'Whether or not you upload it, your UID never appears on any public page or dataset.',
    '不論是否上傳，都不會出現在任何公開的頁面或數據裡。': 'whether uploaded or not, never appears on any public page or dataset.',
    '不上傳：截圖、電腦資訊、帳號密碼。': 'Not uploaded: screenshots, computer information, passwords.',
    '計入統計的規則（採納）：': 'What counts in the statistics:',
    '只算開啟上傳之後、狀態正常的紀錄；開啟前的紀錄與可疑、推算的紀錄只供除錯，不計入統計。':
        'Only OK records from after uploading is turned on count; earlier records and suspicious or inferred ones are only for debugging.',
    '從開啟的那一刻起每 24 小時算一個「上傳日」，每天結束時送出當天的清單。關閉上傳要等當天結束才生效。':
        'Every 24 hours from the moment you turn it on is one “upload day”; at the end of each day that day’s list is sent. Turning uploading off takes effect at the end of the current day.',
    '要連續上傳滿 7 天，之後的紀錄才計入統計；關閉再開啟要重新累積（避免只在好結果時上傳）。':
        'Records only count after 7 consecutive days of uploading; turning it off and on again restarts the count (so people can’t upload only good results).',
    '秘境、合成台掉落的五星聖遺物不一定要每件都點開看，看過的都會計入。但從開啟上傳起每 7 天結算一次「獲得列表上有、卻沒有點開」的件數：整整 7 天都開著上傳、沒點開的不超過這 7 天掉落的 15%，這一期才算通過（只看想看的，掉落數據會偏）。第一期、或上一期沒通過時，這一期要結算通過後才整組計入；上一期通過的話，掉落上傳後馬上計入（這一期結算沒通過的話會撤掉）。強化、重塑等其他紀錄不受影響。':
        'You don’t have to open every 5★ drop from domains or the Strongbox; every one you open counts. But drops that were in the reward list and never opened are settled every 7 days from when you turned uploading on: a period passes if uploading stayed on for all 7 days and no more than 15% of that period’s drops were left unopened (opening only the ones you like would bias the data). For your first period, or after a period that did not pass, a period’s drops are counted once it settles and passes; after a passed period, drops count as soon as they are uploaded (and are withdrawn if that period then fails). Enhance, reshape and other records are not affected.',
    '關閉生效後的紀錄不會上傳。': 'Records after turning off takes effect are not uploaded.',
    '不能刪除單筆紀錄（避免只挑好的結果上傳）；讀錯的紀錄可以報錯，真的需要廢除請寫信說明。':
        'Single records cannot be deleted (so people can’t keep only good results); misread records can be reported, and if one really must be removed, email us.',
    '公開數據會去識別化（不含 UID 與任何使用者代號、以日為單位）。': 'Public data is de-identified (no UID or user identifier, by day).',
    '開啟「保留截圖」時，讀取不完整或可疑的紀錄會自動附上時間最接近的截圖（每筆最多 3 張，送出前塗掉右下角 UID），用來改善辨識。':
        'With “Keep screenshots” on, incomplete or suspicious records automatically get the nearest screenshots attached (up to 3 each, UID blacked out before sending) to improve recognition.',
    '開啟前可以按「預覽將上傳的資料」看實際會送出的內容。': 'Before turning it on, press “Preview upload” to see exactly what will be sent.',
    '詳細說明（收集什麼、存在哪裡、怎麼要求刪除）請看頁面最上方的「隱私政策」。': 'For details (what is collected, where it is stored, how to request deletion) see “Privacy policy” at the top of the page.',
    '要開啟嗎？': 'Turn it on?', '失敗': 'Failed', '有新版本 ↗': 'New version ↗', '更新中，工具會自動重新啟動…': 'Updating; the tool will restart automatically…',
    '工具沒有在執行。': 'The tool is not running.',
    '恢復碼（只顯示這一次）': 'Recovery code (shown only once)',
    '換電腦或重灌時，用這組碼把新電腦加回同一個帳號。請抄下來或存在安全的地方，不要給別人。': 'Use this code to add a new computer to the same account when you switch computers or reinstall. Write it down or keep it somewhere safe, and never give it to anyone.',
    '遺失的話，只要這台電腦還在，可以再產生一組新的（舊的會作廢）。': 'If you lose it, you can generate a new one as long as you still have this computer (the old one stops working).',
    '我已經存好了': 'I have saved it',
    '還沒註冊。註冊後才能上傳紀錄、登入網站查看自己的資料。': 'Not registered. Register to upload records and log in to the website to see your data.',
    '註冊後，所有 UID 預設開啟上傳': 'After registering, uploading is on for every UID by default',
    '（包括註冊前的紀錄，以及之後才讀到的新 UID）；不想上傳的 UID 可以再關閉。': ' (including records from before registering, and UIDs read later); you can turn it off for any UID you don’t want to upload.',
    '沒有註冊時，工具不會送出任何資料。': 'Without registering, the tool sends no data at all.',
    '註冊不需要帳號密碼：會在這台電腦產生一把裝置金鑰（只存在這台電腦，用 Windows 帳號加密保護），並給你一組恢復碼。':
        'Registering needs no username or password: a device key is created on this computer (stored only here, encrypted with your Windows account) and you get a recovery code.',
    '註冊要做一次數秒的計算（防止有人大量註冊假帳號）。': 'Registering runs a few seconds of computation (to stop mass fake registrations).',
    '收集哪些資料、存在哪裡、怎麼要求刪除，請看頁面最上方的「隱私政策」。': 'For what is collected, where it is stored and how to request deletion, see “Privacy policy” at the top of the page.',
    '待上傳（筆）': 'To upload', '註冊前決定；不論是否上傳，UID 都不會公開': 'Decide before registering; your UID is never made public either way',
    '上傳 UID': 'Upload UID', '預覽將上傳的資料': 'Preview upload',
    '「上傳 UID」：勾選時上傳 UID，營運者可用來確認帳號存在、擋假資料；不勾時改送一個只有這台電腦算得出的代號。':
        '“Upload UID”: when checked the UID is uploaded, which lets the operator confirm the account exists and block fake data; when unchecked an alias only this computer can compute is sent instead.',
    '不論哪一種，UID 都不會出現在任何公開的頁面或數據裡。': 'Either way, the UID never appears on any public page or dataset.',
    '要在註冊前決定': 'Decide before registering', '，上傳期間不能更改。': '; it cannot be changed while uploading.',
    '上傳期間不能更改': 'Cannot be changed while uploading', '註冊中…（約數秒）': 'Registering… (a few seconds)', '註冊這台裝置': 'Register this device',
    '・同步中…': ' · syncing…',
    '還沒讀到 UID。進遊戲後打開背包或角色頁，讀到 UID 後會自動開啟上傳。': 'No UID read yet. Open your inventory or character screen in the game; uploading turns on automatically once a UID is read.',
    '已上傳／待上傳（筆）': 'Sent / waiting', '開啟上傳前決定；不論是否上傳，UID 都不會公開': 'Decide before turning uploading on; your UID is never made public either way',
    '已關閉': 'Off', '即將自動開啟': 'Turning on automatically',
    # 第一次設定（2026-12-10）
    '產生恢復碼': 'Create recovery code',
    '註冊不需要帳號密碼：會在這台電腦產生一把裝置金鑰（只存在這台電腦，用 Windows 帳號加密保護）；恢復碼之後需要時再產生。':
        'Registering needs no account or password: a device key is created on this computer (stored only here, protected by your Windows account); you can create a recovery code later when you need one.',
    '還沒有恢復碼。恢復碼用在換電腦或重灌時，把新電腦加回同一個帳號；沒有的話，換電腦後只能重新註冊一個新帳號。需要時按「產生恢復碼」（只顯示一次）。':
        'No recovery code yet. A recovery code adds a new computer to the same account when you switch computers or reinstall; without one, you can only register a new account. Press “Create recovery code” when you need one (it is shown only once).',
    '歡迎使用聖遺物統計工具': 'Welcome to the Artifact Stats Tool',
    '工具已在背景運作（右下角系統匣的圖示），開著原神時會自動記錄聖遺物的取得、強化與重塑。先決定下面幾項，之後都可以在「運作」分頁更改。':
        'The tool is running in the background (the icon in the system tray, bottom right). While Genshin Impact is open, it records the artifacts you get, enhance and reshape. Choose the options below; you can change any of them later on the “Run” tab.',
    '不需要帳號密碼，約需數秒。註冊後才能上傳紀錄、登入網站查看自己的資料；沒有註冊時，工具不會送出任何資料。':
        'No account or password needed; it takes a few seconds. Registering lets you upload records and sign in on the website to see your own data. Without registering, the tool sends nothing.',
    '自動上傳紀錄': 'Upload records automatically',
    '所有 UID 自動開啟上傳，包括註冊前的紀錄，以及之後才讀到的新 UID；不想上傳的 UID 可以再關閉。不勾的話，要在「運作」逐一開啟。':
        'Uploading turns on for every UID, including records from before registering and UIDs seen later; you can turn it off for any UID. If unchecked, turn it on per UID on the “Run” tab.',
    '營運者可用來確認帳號存在、擋假資料；不勾時改送一個只有這台電腦算得出的代號。':
        'Lets the operator confirm the account exists and block fake data. If unchecked, a code that only this computer can compute is sent instead.',
    '不會出現在任何公開的頁面或數據裡。': ' never appears on any public page or in public data.',
    '每張拿去辨識的遊戲畫面另存一份在這台電腦，回報讀錯時可以附圖；會佔用硬碟空間（保留 14 天、最多 2 GB）。':
        'Keeps a copy of every game screen used for recognition on this computer, so you can attach it when reporting a misread. Uses disk space (kept 14 days, up to 2 GB).',
    '完成': 'Done', '儲存中': 'Saving', '未開啟': 'Off', '註冊失敗：': 'Registration failed: ',
    '。可以再按一次「完成」重試，或取消勾選「註冊這台裝置」，之後再到「運作」註冊。':
        '. Press “Done” again to retry, or uncheck “Register this device” and register later on the “Run” tab.',
    '：目前超過 15%，月底結算時仍超過的話，這個 UID 本月的掉落紀錄不計入統計': ': currently over 15%. If it is still over at month end, this UID’s drops for the month are not counted',
    '・月底結算': ' · settled at month end',
    '：目前超過 15%，結算時仍超過的話，這一期的掉落不計入統計': ': currently over 15%. If it is still over when the period settles, its drops are not counted',
    '・期末結算': ' · settled at the end of the period', '・第一期：結算通過後才計入': ' · first period: counted once it settles and passes',
    '關閉上傳': 'Turn off uploading', '繼續上傳': 'Keep uploading', '開啟上傳': 'Turn on uploading',
    '不論哪一種，UID 都不會出現在任何公開的頁面或數據裡。要在開啟上傳前決定，上傳期間不能更改。': 'Either way, the UID never appears on any public page or dataset. Decide before turning uploading on; it cannot be changed while uploading.',
    '新讀到的 UID 會自動開啟上傳；關閉過的 UID 不會被自動重新開啟。': 'Uploading turns on automatically for newly read UIDs; a UID you turned off is never turned back on automatically.',
    '掉落要點開看：': 'Open your drops:',
    '秘境、合成台的獲得列表出現後，點開看過的五星聖遺物都會計入，不用每件都看。': 'When the reward list from a domain or the Strongbox appears, every 5★ artifact you open counts; you don’t have to open them all.',
    '但從開啟上傳起每 7 天結算一次「列表上有、卻沒有點開」的件數：整整 7 天都開著上傳、沒點開的不超過 15% 才算通過；第一期或上一期沒通過時，這一期結算通過後才計入（強化、重塑不受影響）':
        'But drops that were in the list and never opened are settled every 7 days from when you turned uploading on: a period passes if uploading stayed on for all 7 days and no more than 15% were left unopened; for your first period, or after one that did not pass, a period’s drops count once it settles and passes (enhance and reshape are not affected)',
    '（只點開想看的，數據會偏向好結果）。期中只是目前的比例，結算前還來得及拉回來。上面「本期」是這台電腦算的，伺服器以收到的資料為準。':
        ' (opening only the ones you like would bias the data toward good results). Mid-period it is just the current rate, and there is time to bring it back down before it settles. “This period” above is computed on this computer; the server goes by the data it received.',
    '要刪除伺服器上的資料，請寫信到 admin@sywdatalab.com 並附上帳號代號（詳見頁面最上方的「隱私政策」）。':
        'To delete your data on the server, email admin@sywdatalab.com with your account ID (see “Privacy policy” at the top of the page).',
    '立即上傳': 'Upload now', '產生新的恢復碼': 'New recovery code', '選擇不明': 'choice unknown', '讀取失敗：': 'Failed to load: ',
    '未完成': 'unfinished', '原始內容': 'Raw content', '送出的身分：': 'Sent as: ', '截圖附件': 'screenshot attachments',
    '開（讀取不完整的紀錄自動附上）': 'on (attached automatically to incomplete records)', '關（保留截圖沒開）': 'off (Keep screenshots is off)',
    '下載完整內容（JSON）': 'Download everything (JSON)', '編號': 'No.', '內容': 'Content', '沒有要上傳的資料': 'Nothing to upload',
    '關閉上傳？今天剩下的紀錄照樣會上傳，明天起才停止。\\n重新開啟後要再連續上傳滿 7 天，之後的紀錄才計入統計。':
        'Turn off uploading? The rest of today’s records are still uploaded; it stops from tomorrow.\\nAfter turning it on again, records only count after another 7 consecutive days.',
    '產生新的恢復碼？舊的會立刻作廢。': 'Generate a new recovery code? The old one stops working immediately.',
    '連不到統計工具：工具可能已經結束。重新啟動工具（雙擊「聖遺物統計工具.exe」）後，這個頁面會自動重新連線。':
        'Cannot reach the stats tool; it may have been closed. Start it again (double-click “聖遺物統計工具.exe”) and this page reconnects automatically.',
    '工具版本 ': 'tool version ', '其他': 'Other', '代號': 'Alias',
    '移除': 'Remove', '起始日期': 'From', '結束日期': 'To', '上傳中不能移除：先關閉上傳，等關閉生效後再移除': 'Cannot remove while uploading: turn uploading off and wait until it takes effect',
    '輸入的 UID 不一致，沒有移除。': 'The UID you typed does not match; nothing was removed.',
    '一個杯子': '一個杯子', '天才沫大王, 不要再吃了(悲': '天才沫大王, 不要再吃了(悲', '已送出': 'sent', '更新中，工具會自動重新啟動': 'Updating; the tool will restart automatically',
    '月底結算': 'settled at month end', '期末結算': 'settled at the end of the period', '第一期：結算通過後才計入': 'first period: counted once it settles and passes', '有新版本': 'New version', '未鎖': 'unlocked', '讀取中': 'Loading', '連線中': 'Connecting',
}

# 工具程式傳來的文字（繁中原文 → 英文）
SV = {
    '記錄中': 'Recording', '已停止': 'Stopped', '錯誤': 'Error', '正在儲存…': 'Saving…', '等待原神': 'Waiting for Genshin Impact',
    '未找到': 'Not found', '未找到（請開啟原神）': 'Not found (please start Genshin Impact)', '已找到，但視窗已最小化': 'Found, but the window is minimized',
    '暫停（原神不在前景）': 'Paused (Genshin Impact is not in the foreground)', '暫停（原神視窗太小或已最小化）': 'Paused (the game window is too small or minimized)',
    '暫停（原神視窗大部分在螢幕外）': 'Paused (most of the game window is off screen)',
    '暫停（原神視窗大部分在螢幕外，或不在主螢幕上）': 'Paused (most of the game window is off screen, or not on the main display)',
    '原神視窗有一部分在螢幕外，只擷取看得到的部分（建議全螢幕或把視窗移回螢幕內）': 'Part of the game window is off screen; only the visible part is captured (use full screen or move the window back on screen)',
    '強化頁': 'Enhance page', '重塑頁': 'Reshape page', '強化準備': 'Enhance setup', '重塑準備': 'Reshape setup', '角色介面': 'Character screen',
    '合成台': 'Crafting Bench', '祝聖之霜定義': 'Sanctifying Elixir', '背包': 'Inventory', '背包（道具）': 'Inventory (items)',
    '簡體中文': 'Simplified Chinese', '繁體中文': 'Traditional Chinese', '简体中文': 'Simplified Chinese',
    '這個版本不能自動更新，請到測試頁下載新版': 'This version cannot update itself; please download the new version from the website',
    '目前沒有新版本': 'There is no new version right now',
    '這個 UID 正在上傳，不能移除。請先按「關閉上傳」，等關閉生效（當天結束）後再移除。':
        'This UID is uploading and cannot be removed. Press “Turn off uploading” first and remove it once that takes effect (at the end of the current day).',
    '這個 UID 還有沒送出的每日清單，等工具連上伺服器送出後再移除。': 'This UID still has daily lists that were not sent. Remove it after the tool reconnects and sends them.',
    '原神正在記錄這個 UID，請先關閉原神再移除。': 'Genshin Impact is recording this UID right now. Close the game first, then remove it.',
    '找不到這個 UID。': 'UID not found.',
    '詳情卡': 'detail card', '強化': 'enhance', '重塑': 'reshape', '畫面': 'frame',
}
SV_RE = [
    (r'已找到（(\d+)×(\d+)）', 'Found ($1×$2)'),
    (r'擷取失敗（(.*)；原神要在主螢幕上）', 'Capture failed ($1; the game must be on the main display)'),
    (r'(\d+) 秒沒有新畫面，重新建立擷取（第 (\d+) 次）', 'No new frames for $1 s; restarting capture (attempt $2)'),
    (r'連不上伺服器（(.*)），稍後自動重試', 'Cannot reach the server ($1); retrying automatically later'),
    (r'上傳失敗：(.*)', 'Upload failed: $1'),
    (r'第 (\d+) 份清單送出失敗：(.*)', 'Sending daily list $1 failed: $2'),
    (r'截圖上傳失敗（紀錄 #(\d+)）：(.*)', 'Screenshot upload failed (record #$1): $2'),
    (r'上傳發生錯誤：(.*)', 'Upload error: $1'),
    (r'上傳功能無法使用：(.*)', 'Uploading is unavailable: $1'),
    (r'不認得的語言：(.*)', 'Unknown language: $1'),
    (r'無法建立裝置金鑰：(.*)', 'Could not create the device key: $1'),
    (r'讀不到裝置金鑰：(.*)', 'Could not read the device key: $1'),
]

# Python 端（狀態視窗、系統匣、通知）
PY = {
    '統計工具已在背景執行，開啟原神後會自動記錄。點系統匣圖示可開啟主畫面。':
        'The stats tool is running in the background and will record automatically once Genshin Impact starts. Click the tray icon to open the main page.',
    '聖遺物統計工具': 'Artifact Stats Tool', '開啟主畫面': 'Open main page', '隱藏狀態視窗': 'Hide status window', '顯示狀態視窗': 'Show status window',
    '結束': 'Quit', '偵測到原神，開始記錄聖遺物。點系統匣圖示可開啟主畫面。': 'Genshin Impact detected; recording artifacts. Click the tray icon to open the main page.',
    '開啟日誌資料夾': 'Open log folder', '隱藏到背景': 'Hide to background', '最近的紀錄': 'Recent log',
    '原神視窗': 'Genshin window', '引擎狀態': 'Engine', '檢查速度': 'Check rate', '背景讀字': 'Background reading', 'UID': 'UID', '本次紀錄': 'This session',
    '尚未讀到': 'Not read yet', '每秒 {fps} 幀': '{fps} frames/s', '（落後中）': ' (falling behind)',
    '排隊 {q} 件{warn}・已完成 {done} 件・累計 {busy} 秒': '{q} queued{warn} · {done} done · {busy} s total',
    '詳情卡 {card}・鎖頭變化 {lock}・強化 {enhance}・重塑 {reshape}': 'Detail cards {card} · lock changes {lock} · enhance {enhance} · reshape {reshape}',
    '平常（找詳情卡、W/S 圖示）': 'Normal (looking for detail cards, W/S icons)', '強化／重塑頁': 'Enhance / reshape page', '強化結果（全速）': 'Enhance result (full speed)',
}
