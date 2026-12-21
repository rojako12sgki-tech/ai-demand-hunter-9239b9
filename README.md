# AI Demand Hunter v2 (cloud)
تشغيل محلي للتجربة: python main.py --once   |   مستمر: python main.py
في السحابة: GitHub Actions يشغّل python main.py --once كل 5 دقائق (ملف .github/workflows/hunter.yml)
الأسرار تُحفظ في GitHub Secrets: NTFY_TOPIC و GROQ_API_KEY و GEMINI_API_KEY و OPENROUTER_API_KEY
أوامر: python cli.py  (rank لترتيب المصادر حسب النشاط)
