/** 桌面记忆设置使用独立字典，与插件管理器其余页面的词条分开维护。 */
export const zh = {
  title: '长期记忆',
  summary: '在本机保存对话、工具结果和电脑操作记录，供后续任务查阅。',
  learn: '自动整理',
  learnHint: '从你明确说出的偏好、约定、结论和流程中提取摘要，限当前工作目录使用。',
  recall: '自动召回',
  recallHint: '回答前将最多 3 条相关摘要发给当前模型。过期或停用的摘要会跳过。',
  manage: '记忆管理',
  manageHint: '查看和修正摘要，搜索原始记录，导入或导出记忆。',
  open: '管理记忆',
  loading: '正在读取设置…',
  failed: '无法完成操作。请在记忆管理中检查本机数据库连接。',
  retry: '重试',
} satisfies Record<string, string>

/** 英语设置文案，键名与中文设置页一致。 */
export const en = {
  title: 'Long-term memory',
  summary: 'Save conversations, tool results and computer actions on this device for future tasks.',
  learn: 'Organize automatically',
  learnHint: 'Summarize explicit preferences, agreements, decisions and procedures for this working directory.',
  recall: 'Recall automatically',
  recallHint: 'Send up to 3 relevant summaries to the current model before it replies. Skip expired and disabled summaries.',
  manage: 'Memory management',
  manageHint: 'Review summaries, search original records and import or export memories.',
  open: 'Manage memories',
  loading: 'Loading settings…',
  failed: 'The operation failed. Check the local database connection in memory management.',
  retry: 'Retry',
} satisfies Record<keyof typeof zh, string>

/** 日语设置文案，键名与中文设置页一致。 */
export const ja = {
  title: '長期メモリ',
  summary: '会話、ツールの結果、パソコンの操作をこの端末に保存します。',
  learn: '自動整理',
  learnHint: '明示した好み、合意、結論、手順を作業フォルダーごとに要約します。',
  recall: '自動参照',
  recallHint: '回答前に関連のある有効な要約を最大 3 件、現在のモデルに送信します。',
  manage: 'メモリ管理',
  manageHint: '要約の修正、記録の検索、インポートとエクスポートができます。',
  open: 'メモリを管理',
  loading: '設定を読み込んでいます…',
  failed: '処理に失敗しました。メモリ管理でローカルデータベース接続を確認してください。',
  retry: '再試行',
} satisfies Record<keyof typeof zh, string>

/** 西班牙语设置文案，键名与中文设置页一致。 */
export const es = {
  title: 'Memoria a largo plazo',
  summary: 'Guarda conversaciones, resultados de herramientas y acciones en este dispositivo.',
  learn: 'Organizar automáticamente',
  learnHint: 'Resume preferencias, acuerdos, conclusiones y procesos explícitos para esta carpeta.',
  recall: 'Recuperar automáticamente',
  recallHint: 'Envía hasta 3 resúmenes relevantes y vigentes al modelo actual antes de responder.',
  manage: 'Gestión de memoria',
  manageHint: 'Revisa resúmenes, busca registros e importa o exporta memorias.',
  open: 'Gestionar memoria',
  loading: 'Cargando ajustes…',
  failed: 'Error de operación. Comprueba la conexión local en la gestión de memoria.',
  retry: 'Reintentar',
} satisfies Record<keyof typeof zh, string>

/** 法语设置文案，键名与中文设置页一致。 */
export const fr = {
  title: 'Mémoire à long terme',
  summary: 'Enregistre les conversations, les résultats des outils et les actions sur cet appareil.',
  learn: 'Organisation automatique',
  learnHint: 'Résume les préférences, accords, conclusions et procédures explicites pour ce dossier.',
  recall: 'Rappel automatique',
  recallHint: 'Transmet au modèle actuel jusqu’à 3 résumés pertinents et actifs avant la réponse.',
  manage: 'Gestion de la mémoire',
  manageHint: 'Vérifiez les résumés, recherchez des entrées, importez ou exportez la mémoire.',
  open: 'Gérer la mémoire',
  loading: 'Chargement des réglages…',
  failed: 'Échec de l’opération. Vérifiez la connexion locale dans la gestion de la mémoire.',
  retry: 'Réessayer',
} satisfies Record<keyof typeof zh, string>

/** 德语设置文案，键名与中文设置页一致。 */
export const de = {
  title: 'Langzeitgedächtnis',
  summary: 'Speichert Gespräche, Werkzeugergebnisse und Aktionen auf diesem Gerät.',
  learn: 'Automatisch ordnen',
  learnHint: 'Fasst ausdrückliche Vorlieben, Absprachen, Ergebnisse und Abläufe für diesen Ordner zusammen.',
  recall: 'Automatisch abrufen',
  recallHint: 'Sendet vor der Antwort bis zu 3 relevante und gültige Zusammenfassungen an das aktuelle Modell.',
  manage: 'Speicherverwaltung',
  manageHint: 'Zusammenfassungen prüfen, Einträge suchen und Erinnerungen importieren oder exportieren.',
  open: 'Speicher verwalten',
  loading: 'Einstellungen werden geladen…',
  failed: 'Vorgang fehlgeschlagen. Prüfe die lokale Datenbankverbindung in der Speicherverwaltung.',
  retry: 'Erneut versuchen',
} satisfies Record<keyof typeof zh, string>

/** 俄语设置文案，键名与中文设置页一致。 */
export const ru = {
  title: 'Долговременная память',
  summary: 'Сохраняет диалоги, результаты инструментов и действия на этом устройстве.',
  learn: 'Автоматическая обработка',
  learnHint: 'Выделяет явные предпочтения, договорённости, выводы и процедуры для текущей папки.',
  recall: 'Автоматический поиск',
  recallHint: 'Перед ответом отправляет текущей модели до 3 актуальных подходящих записей.',
  manage: 'Управление памятью',
  manageHint: 'Проверяйте сводки, ищите записи, импортируйте и экспортируйте память.',
  open: 'Управление памятью',
  loading: 'Загрузка настроек…',
  failed: 'Ошибка операции. Проверьте подключение к локальной базе в управлении памятью.',
  retry: 'Повторить',
} satisfies Record<keyof typeof zh, string>

/** 葡萄牙语设置文案，键名与中文设置页一致。 */
export const pt = {
  title: 'Memória de longo prazo',
  summary: 'Guarda conversas, resultados de ferramentas e ações neste dispositivo.',
  learn: 'Organizar automaticamente',
  learnHint: 'Resume preferências, acordos, conclusões e procedimentos explícitos para esta pasta.',
  recall: 'Recuperar automaticamente',
  recallHint: 'Envia até 3 resumos relevantes e ativos ao modelo atual antes da resposta.',
  manage: 'Gestão da memória',
  manageHint: 'Revise resumos, pesquise registros, importe ou exporte memórias.',
  open: 'Gerenciar memória',
  loading: 'Carregando ajustes…',
  failed: 'Falha na operação. Verifique a conexão local na gestão da memória.',
  retry: 'Tentar novamente',
} satisfies Record<keyof typeof zh, string>
