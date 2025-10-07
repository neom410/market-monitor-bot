import requests
import time
import re
import os
from datetime import datetime, timedelta
from flask import Flask, request
import threading

app = Flask(__name__)

# Variabili globali
telegram_chat_id = None
last_update_id = 0

class TelegramNotifier:
    def __init__(self):
        self.token = os.getenv('TELEGRAM_TOKEN')
        self.base_url = f"https://api.telegram.org/bot{self.token}"
        self.chat_id = None
    
    def find_chat_id(self):
        """Trova automaticamente il Chat ID"""
        global telegram_chat_id
        
        if telegram_chat_id:
            self.chat_id = telegram_chat_id
            return True
            
        url = f"{self.base_url}/getUpdates"
        try:
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                data = response.json()
                if data['result']:
                    # Prendi l'ultimo messaggio ricevuto
                    last_message = data['result'][-1]
                    chat_id = last_message['message']['chat']['id']
                    self.chat_id = chat_id
                    telegram_chat_id = chat_id
                    print(f"✅ Chat ID trovato: {chat_id}")
                    return True
            print("❌ Nessun messaggio trovato. Invia un messaggio al bot prima.")
            return False
        except Exception as e:
            print(f"❌ Errore nel trovare Chat ID: {e}")
            return False
    
    def send_message(self, text, chat_id=None):
        """Invia messaggio su Telegram"""
        if not self.token:
            print("❌ Token Telegram non configurato")
            return False
            
        target_chat_id = chat_id or self.chat_id
        if not target_chat_id:
            print("❌ Chat ID non disponibile")
            return False
            
        url = f"{self.base_url}/sendMessage"
        payload = {
            'chat_id': target_chat_id,
            'text': text,
            'parse_mode': 'HTML'
        }
        try:
            response = requests.post(url, json=payload, timeout=10)
            if response.status_code == 200:
                return True
            else:
                print(f"❌ Errore Telegram API: {response.status_code}")
                return False
        except Exception as e:
            print(f"❌ Errore invio messaggio: {e}")
            return False
    
    def send_alert(self, news_item, impact_score, direction):
        """Invia alert formattato"""
        direction_emoji = "🟢" if direction == "up" else "🔴" if direction == "down" else "⚪"
        
        message = f"""
{direction_emoji} <b>CATALIZZATORE RILEVATO</b> {direction_emoji}

📰 {news_item['title']}

📊 <b>Score:</b> {impact_score}/15
🎯 <b>Direzione:</b> {direction.upper()}
📡 {news_item.get('publisher', {}).get('name', 'Unknown')}
⏰ {datetime.now().strftime('%H:%M:%S')}
        """
        return self.send_message(message.strip())

class PriceMovementMonitor:
    def __init__(self):
        self.api_key = os.getenv('POLYGON_API_KEY')
        self.base_url = "https://api.polygon.io/v2/reference/news"
        self.call_count = 0
        self.last_call_time = datetime.now()
        
        self.price_catalysts = {
            'immediate_impact': [
                r'fed.*rate', r'interest rate', r'\bcpi\b', r'inflation',
                r'jobs report', r'nonfarm payrolls', r'government shutdown',
                r'tariff', r'retail sales', r'gdp', r'federal reserve'
            ],
            'market_movers': [
                r'surge', r'soar', r'jump', r'rally', r'spike',
                r'plunge', r'tumble', r'crash', r'collapse', r'selloff'
            ]
        }
    
    def get_news(self):
        """Recupera news recenti"""
        # Rate limiting
        if self.call_count >= 5:
            time_since_last = (datetime.now() - self.last_call_time).total_seconds()
            if time_since_last < 60:
                time.sleep(60 - time_since_last)
            self.call_count = 0
            self.last_call_time = datetime.now()
        
        since_time = (datetime.now() - timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
        url = f"{self.base_url}?limit=15&published_utc.gte={since_time}&apiKey={self.api_key}"
        
        try:
            response = requests.get(url)
            self.call_count += 1
            if response.status_code == 200:
                return response.json().get('results', [])
            else:
                print(f"❌ Errore API Polygon: {response.status_code}")
                return []
        except Exception as e:
            print(f"❌ Errore connessione: {e}")
            return []
    
    def analyze_impact(self, news_item):
        title = news_item.get('title', '').lower()
        description = news_item.get('description', '').lower()
        full_text = f"{title} {description}"
        
        impact_score = 0
        direction = "neutral"
        
        # Check catalizzatori macro
        for patterns in self.price_catalysts.values():
            for pattern in patterns:
                if re.search(pattern, full_text, re.IGNORECASE):
                    impact_score += 3
        
        # Determina direzione
        if any(word in title for word in ['surge', 'soar', 'jump', 'rally', 'beat', 'raise']):
            direction = "up"
        elif any(word in title for word in ['plunge', 'tumble', 'crash', 'drop', 'miss', 'cut']):
            direction = "down"
        
        return impact_score, direction

def monitor_loop():
    """Loop principale di monitoraggio"""
    telegram = TelegramNotifier()
    monitor = PriceMovementMonitor()
    
    print("🔄 Avvio loop di monitoraggio...")
    
    while True:
        try:
            # Verifica se abbiamo il Chat ID
            if not telegram.chat_id and not telegram.find_chat_id():
                print("⏳ In attesa del Chat ID... Invia un messaggio al bot!")
                time.sleep(30)
                continue
            
            # Esegui il check delle news
            news_items = monitor.get_news()
            alerts_sent = 0
            
            for news in news_items:
                impact_score, direction = monitor.analyze_impact(news)
                
                if impact_score >= 6:  # Solo catalizzatori significativi
                    if telegram.send_alert(news, impact_score, direction):
                        alerts_sent += 1
                        time.sleep(1)  # Pausa tra gli alert
            
            if alerts_sent > 0:
                print(f"✅ Inviati {alerts_sent} alert alle {datetime.now().strftime('%H:%M')}")
            else:
                print(f"✅ Check completato alle {datetime.now().strftime('%H:%M')}")
            
            # Aspetta 5 minuti tra i check
            time.sleep(300)
            
        except Exception as e:
            print(f"❌ Errore nel loop: {e}")
            time.sleep(60)

@app.route('/')
def home():
    return """
    <h1>🤖 Market Monitor Bot</h1>
    <p>Bot attivo e funzionante!</p>
    <p>Per configurare:</p>
    <ol>
        <li>Crea bot su @BotFather</li>
        <li>Invia UN messaggio al tuo bot</li>
        <li>Il sistema troverà automaticamente il tuo Chat ID</li>
    </ol>
    """

@app.route('/health')
def health():
    return {"status": "active", "timestamp": datetime.now().isoformat()}

@app.route('/test-alert')
def test_alert():
    """Endpoint per testare gli alert"""
    telegram = TelegramNotifier()
    if telegram.find_chat_id():
        test_news = {
            'title': 'TEST: Fed Announces Rate Decision - Market Surges',
            'publisher': {'name': 'Test System'}
        }
        success = telegram.send_alert(test_news, 8, "up")
        return f"Alert di test {'inviato' if success else 'fallito'}"
    return "Chat ID non trovato. Invia un messaggio al bot prima."

def start_monitor():
    """Avvia il monitoraggio in un thread separato"""
    time.sleep(2)  # Aspetta che Flask sia avviato
    monitor_thread = threading.Thread(target=monitor_loop, daemon=True)
    monitor_thread.start()
    print("🎯 Monitoraggio avviato in background")

if __name__ == "__main__":
    # Verifica configurazione
    required_vars = ['POLYGON_API_KEY', 'TELEGRAM_TOKEN']
    missing_vars = [var for var in required_vars if not os.getenv(var)]
    
    if missing_vars:
        print(f"❌ Variabili mancanti: {missing_vars}")
        print("🔧 Configurale in Secrets (icona lucchetto)")
        print("   - POLYGON_API_KEY: La tua API Key di Polygon")
        print("   - TELEGRAM_TOKEN: Token da @BotFather")
    else:
        print("✅ Configurazione OK")
        print("🤖 Per completare la setup:")
        print("   1. Invia UN messaggio qualsiasi al tuo bot Telegram")
        print("   2. Il sistema troverà automaticamente il tuo Chat ID")
        print("   3. Gli alert inizieranno ad arrivare!")
        
        # Avvia il monitoraggio
        start_monitor()
    
    # Avvia Flask (obbligatorio per Replit)
    app.run(host='0.0.0.0', port=5000)
