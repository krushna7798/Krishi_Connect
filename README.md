# 🌾 Krishi Connect

**Krishi Connect** (*From Crop Health to Market Wealth — All in One Platform*) is a full-stack agricultural web platform built with **Django** and **Bootstrap 5**. It connects farmers directly with consumers, provides AI-powered crop disease detection, tracks live mandi prices and weather forecasts, scrapes government agricultural schemes, and includes an NLP-driven farming assistant chatbot.

---

## 🚀 Key Features

### 👨‍🌾 Farmer Module (`farmer/`)
* **Product & Inventory Management:** List farm produce with category tags, pricing, stock tracking, and product images, alongside complete sales history analytics.
* **AI Crop Disease Prediction:** Upload leaf/crop images (`disease_prediction.html`) for automated disease diagnosis with saved prediction history (`prediction_history.html`).
* **Government Schemes Scraper:** Automated Django management command (`python manage.py scrape_schemes`) to fetch and display agricultural schemes, eligibility criteria, and benefits (`govt_schemes.html`).
* **Weather & Live Market Prices:** Integrated weather forecasts (`weather.html`) and real-time mandi pricing (`market_prices.html`) to support harvest and selling decisions.
* **Farmer Profiles & Community:** Public farmer profiles (`farmer_profile.html`) with a follower system (`farmer_followers.html`) so consumers can follow trusted growers.

### 🛒 Consumer Module (`consumer/`)
* **Direct-to-Consumer Marketplace:** Browse farm-fresh produce directly from growers, manage shopping carts, and place orders without middlemen (`consumer_dashboard.html`).
* **Razorpay Payment & Delivery OTP Verification:** Integrated online checkout (`payment.html`) with Razorpay order/payment tracking, refund status management, and secure delivery OTP verification.
* **Real-Time Notifications & Reviews:** In-app notification system for order updates and product review/rating functionality.
* **Automated Cart/Item Cleanup:** Utility module (`cleanup_expired_items.py`) to maintain clean cart and listing states.

### 🤖 AI Chatbot & Localization (`krishiconnect/` & `static/`)
* **Intent-Based Agri-Chatbot:** Built with custom ML training (`train_bot.py`, `intents.json`, `chatbot_model.pkl`, `chatbot_logic.py`) to answer farmer and buyer queries in real time (`chat.html`).
* **Multilingual Support:** Client-side translation support (`static/translations.js`) for regional accessibility.

### 🔐 Account & Authentication (`account/`)
* **User Profiles & Security:** Custom user profiles with city/address details, signup/login flows, OTP verification (`verify_otp.html`), and password recovery (`forgot_password.html`, `reset_password.html`).

---

## 🛠️ Tech Stack

* **Backend:** Python 3.11, Django
* **Frontend:** HTML5, CSS3, Bootstrap 5, JavaScript (`translations.js`)
* **Database:** SQLite (`db.sqlite3`)
* **Machine Learning & NLP:** Scikit-learn / Pickle (`chatbot_model.pkl`, `bot_responses.pkl`), Computer Vision / Deep Learning for leaf disease classification
* **Payments & Integrations:** Razorpay Payment Gateway, Web Scraping (`scrape_schemes.py`)

---

## 📂 Project Structure

```text
Krishi_Connect/
├── .gitignore
├── README.md
├── requirements.txt
└── krishiconnect/                  # Django project root
    ├── manage.py
    ├── db.sqlite3
    ├── account/                    # User authentication, OTP verification, and profiles
    │   ├── migrations/
    │   ├── admin.py
    │   ├── apps.py
    │   ├── forms.py
    │   ├── models.py
    │   ├── urls.py
    │   └── views.py
    ├── consumer/                   # Marketplace, cart, Razorpay orders, reviews & notifications
    │   ├── migrations/
    │   ├── admin.py
    │   ├── apps.py
    │   ├── cleanup_expired_items.py
    │   ├── models.py
    │   ├── urls.py
    │   └── views.py
    ├── farmer/                     # Crop listings, disease prediction, weather, market & schemes
    │   ├── management/
    │   │   └── commands/
    │   │       └── scrape_schemes.py
    │   ├── migrations/
    │   ├── admin.py
    │   ├── apps.py
    │   ├── config.py
    │   ├── forms.py
    │   ├── models.py
    │   ├── urls.py
    │   └── views.py
    ├── krishiconnect/              # Core project settings, URLs, and NLP chatbot engine
    │   ├── asgi.py
    │   ├── bot_responses.pkl
    │   ├── chatbot_logic.py
    │   ├── chatbot_model.pkl
    │   ├── intents.json
    │   ├── settings.py
    │   ├── train_bot.py
    │   ├── urls.py
    │   ├── views.py
    │   └── wsgi.py
    ├── media/                      # Uploaded user content
    │   ├── predictions/            # Uploaded crop/leaf images for disease diagnosis
    │   ├── products/               # Produce listing images
    │   └── profile_pics/           # User profile avatars
    ├── static/
    │   └── translations.js         # Multi-language UI translation script
    └── templates/                  # Django HTML templates (Bootstrap 5)
        ├── base.html
        ├── index.html
        ├── login.html
        ├── signup.html
        ├── verify_otp.html
        ├── forgot_password.html
        ├── reset_password.html
        ├── farmer_dashboard.html
        ├── farmer_profile.html
        ├── farmer_followers.html
        ├── consumer_dashboard.html
        ├── payment.html
        ├── sales_history.html
        ├── disease_prediction.html
        ├── prediction_history.html
        ├── market_prices.html
        ├── govt_schemes.html
        ├── weather.html
        └── chat.html
