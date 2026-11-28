from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse, JsonResponse
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.db.models import Count, Prefetch, JSONField
from farmer.models import Product, PredictionHistory, GovernmentScheme
from consumer.models import Order, OrderItem, Notification, ProductReview
from .forms import ProductForm
import random
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from datetime import timedelta, datetime
import csv
from .config import API_KEY
import json
from urllib.request import urlopen
from urllib.parse import urlencode
import razorpay
import difflib
from django.core.paginator import Paginator
import requests, threading
import base64
from django.core.files.base import ContentFile
from bs4 import BeautifulSoup
import cloudscraper
from ddgs import DDGS
import re 
import logging

logger = logging.getLogger(__name__)

def fetch_historical_prices(commodity, city):
    """
    Fetches historical mandi prices using the data.gov.in API.
    """
    dates = []
    prices = []
    try:
        api_key = settings.DATA_GOV_API_KEY
        # The standard resource ID for Daily Mandi prices on data.gov.in
        resource_id = "9ef84268-d588-465a-a308-a864a43d0070" 
        url = f"https://api.data.gov.in/resource/{resource_id}"
        
        params = {
            "api-key": api_key,
            "format": "json",
            "limit": 30,  # Get up to 30 recent records
            "filters[state]": "Maharashtra",
            "filters[district]": city.upper(),
            "filters[commodity]": commodity.upper()
        }
        
        response = requests.get(url, params=params, timeout=10)
        if response.status_code == 200:
            data = response.json()
            records = data.get('records', [])
            
            # The API usually returns newest records first. Reverse it so the chart plots oldest -> newest.
            for record in reversed(records):
                date_str = record.get('arrival_date', '')
                modal_price = record.get('modal_price')
                
                if not modal_price:
                    # Fallback to average of min and max if modal price is missing
                    min_p = float(record.get('min_price', 0))
                    max_p = float(record.get('max_price', 0))
                    modal_price = (min_p + max_p) / 2
                else:
                    modal_price = float(modal_price)
                    
                if date_str and modal_price > 0:
                    try:
                        # Parse DD/MM/YYYY and format it to 'MMM DD' (e.g., 'Jan 01')
                        dt = datetime.strptime(date_str, '%d/%m/%Y')
                        date_str = dt.strftime('%b %d')
                    except ValueError:
                        pass # Keep original string if parsing fails
                        
                    dates.append(date_str)
                    prices.append(modal_price)
    except Exception as e:
        logger.error(f"Failed to fetch actual historical data for {commodity} in {city}: {e}")
        
    return dates, prices

@login_required

def farmer_dashboard(request):
   
    product_to_edit = None
    if request.GET.get('edit_id'):
        product_to_edit = get_object_or_404(Product, id=request.GET.get('edit_id'), farmer=request.user)

    if request.method == 'POST':
        # Handle Clear Notifications
        if 'clear_notifications' in request.POST:
            Notification.objects.filter(user=request.user).delete()
            messages.success(request, 'Notifications cleared successfully!')
            return redirect('farmer:farmer_dashboard')
        # Handle Profile Update
        if 'update_profile' in request.POST:
            try:
                user = request.user
                user.first_name = request.POST.get('first_name', user.first_name)
                user.last_name = request.POST.get('last_name', user.last_name)
                user.save()
                
                profile = request.user.userprofile
                profile.phone = request.POST.get('phone', profile.phone)
                profile.address = request.POST.get('address', profile.address)
                profile.city = request.POST.get('city', profile.city)

                if 'image' in request.FILES:
                    profile.image = request.FILES['image']
                profile.save()
                messages.success(request, 'Profile updated successfully!')
            except Exception as e:
                messages.error(request, f'Error updating profile: {e}')
            return redirect('farmer:farmer_dashboard')

        if 'delete_product' in request.POST:
            try:
                product_id = request.POST.get('product_id')
                product = get_object_or_404(Product, id=product_id, farmer=request.user)
                product.delete()
                messages.success(request, 'Product deleted successfully!')
            except Exception as e:
                messages.error(request, f'Error deleting product: {e}')
            return redirect('farmer:farmer_dashboard')

        try:
            profile = request.user.userprofile
            if not profile.address or not profile.phone:
                messages.error(request, 'Please add your Address and Phone Number in your profile before adding a product.')
                return redirect('farmer:farmer_dashboard')
        except Exception:
            messages.error(request, 'Please complete your profile details.')
            return redirect('farmer:farmer_dashboard')

        edit_id = request.POST.get('edit_id')
        if edit_id:
            product_instance = get_object_or_404(Product, id=edit_id, farmer=request.user)
            form = ProductForm(request.POST, request.FILES, instance=product_instance)
        else:
            form = ProductForm(request.POST, request.FILES)

        if form.is_valid():
            product = form.save(commit=False)
            product.farmer = request.user
            product.save()
            messages.success(request, 'Product updated successfully!' if edit_id else 'Product added successfully!')
        else:
            action = "updating" if edit_id else "adding"
            messages.error(request, f'Error {action} product: {form.errors}')
        return redirect('farmer:farmer_dashboard')

    products = Product.objects.filter(farmer=request.user)
    form = ProductForm(instance=product_to_edit) if product_to_edit else ProductForm()
    try:
        user_profile = request.user.userprofile
    except Exception:
        user_profile = None
    
    # Fetch notifications (recent orders)
    notifications = Notification.objects.filter(user=request.user).select_related('sender').order_by('-created_at')[:5]

    # Fetch sent messages/replies
    sent_messages = Notification.objects.filter(sender=request.user).select_related('user').order_by('-created_at')[:10]

    # Fetch reviews
    reviews = ProductReview.objects.filter(product__farmer=request.user).select_related('product', 'user').order_by('-created_at')
    
    cities = [
        "Ahmednagar (अहमदनगर)", "Akola (अकोला)", "Amravati (अमरावती)", "Chhatrapati Sambhajinagar (छत्रपती संभाजीनगर )", 
        "Beed (बीड)", "Bhandara (भंडारा)", "Buldhana (बुलढाणा)", "Chandrapur (चंद्रपूर)", "Dhule (धुळे)", 
        "Gadchiroli (गडचिरोली)", "Gondia (गोंदिया)", "Hingoli (हिंगोली)", "Jalgaon (जळगाव)", "Jalna (जालना)", 
        "Kolhapur (कोल्हापूर)", "Latur (लातूर)", "Mumbai (मुंबई)", "Nagpur (नागपूर)", "Nanded (नांदेड)", 
        "Nandurbar (नंदुरबार)", "Nashik (नाशिक)", "Dharashiv (धाराशिव)", "Palghar (पालघर)", 
        "Parbhani (परभणी)", "Pune (पुणे)", "Raigad (रायगड)", "Ratnagiri (रत्नागिरी)", "Sangli (सांगली)", 
        "Satara (सातारा)", "Sindhudurg (सिंधुदुर्ग)", "Solapur (सोलापूर)", "Thane (ठाणे)", "Wardha (वर्धा)", 
        "Washim (वाशिम)", "Yavatmal (यवतमाळ)"
    ]

    # Check if profile is complete
    profile_incomplete = False
    if user_profile and (not user_profile.phone or not user_profile.address or not user_profile.city):
        profile_incomplete = True

    return render(request, 'farmer_dashboard.html', {'products': products, 'product_to_edit': product_to_edit, 'form': form, 'user_profile': user_profile, 'notifications': notifications, 'sent_messages': sent_messages, 'reviews': reviews, 'cities': cities, 'profile_incomplete': profile_incomplete})

def get_accuweather_icon_url(icon_code):
    if icon_code is None:
        return None
    try:
        return f"https://developer.accuweather.com/sites/default/files/{int(icon_code):02d}-s.png"
    except (ValueError, TypeError):
        return None

@login_required
def weather_info(request):
    weather_data = None
    searched_city = None
    forecast_data = None
    api_key = settings.ACCUWEATHER_API_KEY
    base_url = 'http://dataservice.accuweather.com'
    error_message = None

    if 'term' in request.GET:
        term = request.GET.get('term')
        try:
            autocomplete_url = f'{base_url}/locations/v1/cities/autocomplete'
            params = {'apikey': api_key, 'q': term}
            response = requests.get(autocomplete_url, params=params, timeout=5)
            response.raise_for_status()  # Raise an exception for bad status codes (4xx or 5xx)
            data = response.json()
            suggestions = [{'label': f"{item['LocalizedName']}, {item['AdministrativeArea']['ID']}, {item['Country']['ID']}", 'value': item['LocalizedName']} for item in data]
            return JsonResponse(suggestions, safe=False)
        except requests.exceptions.RequestException as e:
            logger.error(f"AccuWeather autocomplete failed: {e}")
            return JsonResponse([], safe=False)

    if request.method == 'POST':
        city = request.POST.get('city')
        lat = request.POST.get('lat')
        lon = request.POST.get('lon')
        location_key = None

        try:
            # 1. Get Location Key
            if lat and lon:
                geo_url = f'{base_url}/locations/v1/cities/geoposition/search'
                params = {'apikey': api_key, 'q': f"{lat},{lon}"}
                query_string = urlencode(params)
                with urlopen(f'{geo_url}?{query_string}') as response:
                    location = json.loads(response.read().decode())
                    if location:
                        location_key = location['Key']
                        searched_city = f"{location['LocalizedName']}, {location['AdministrativeArea']['ID']}, {location['Country']['ID']}"
            
                response = requests.get(geo_url, params=params, timeout=5)
                response.raise_for_status()
                location = response.json()
                if location:
                    location_key = location['Key']
                    searched_city = f"{location['LocalizedName']}, {location['AdministrativeArea']['ID']}, {location['Country']['ID']}"
            elif city:
                search_url = f'{base_url}/locations/v1/cities/search'
                params = {'apikey': api_key, 'q': city}
                query_string = urlencode(params)
                with urlopen(f'{search_url}?{query_string}') as response:
                    locations = json.loads(response.read().decode())
                    if locations:
                        location = locations[0]
                        location_key = location['Key']
                        searched_city = f"{location['LocalizedName']}, {location['AdministrativeArea']['ID']}, {location['Country']['ID']}"
                response = requests.get(search_url, params=params, timeout=5)
                response.raise_for_status()
                locations = response.json()
                if locations:
                    location = locations[0]
                    location_key = location['Key']
                    searched_city = f"{location['LocalizedName']}, {location['AdministrativeArea']['ID']}, {location['Country']['ID']}"
                else:
                    error_message = f"Could not find location for '{city}'."

            # 2. Get Weather Data if we have a key
            if location_key:
                # 2. Get Current Conditions
                conditions_url = f'{base_url}/currentconditions/v1/{location_key}'
                params = {'apikey': api_key, 'details': 'true'}
                response = requests.get(conditions_url, params=params, timeout=5)
                response.raise_for_status()
                data = response.json()
                weather_data = data[0] if data else None
                if weather_data and 'WeatherIcon' in weather_data:
                    weather_data['IconUrl'] = get_accuweather_icon_url(weather_data['WeatherIcon'])
                
                forecast_url = f'{base_url}/forecasts/v1/daily/5day/{location_key}'
                params = {'apikey': api_key, 'metric': 'true'}
                response = requests.get(forecast_url, params=params, timeout=5)
                response.raise_for_status()
                forecast_data = response.json()
                if forecast_data and 'DailyForecasts' in forecast_data:
                    for day in forecast_data['DailyForecasts']:
                        if 'Day' in day:
                            day['Day']['IconUrl'] = get_accuweather_icon_url(day['Day'].get('Icon'))
                        if 'Night' in day:
                            day['Night']['IconUrl'] = get_accuweather_icon_url(day['Night'].get('Icon'))
            elif not error_message:
                error_message = "Location key could not be determined."

        except requests.exceptions.HTTPError as e:
            if e.response.status_code in [401, 403]:
                error_message = "The weather service API key is invalid or has expired. Please check the key."
            elif e.response.status_code == 503:
                error_message = "The weather service is temporarily unavailable or the API key has exceeded its daily limit."
            else:
                error_message = f"An error occurred while fetching weather data: {e.response.json().get('Message', e)}"
            logger.error(f"AccuWeather API HTTP error: {e}")
        except requests.exceptions.RequestException as e:
            error_message = f"Could not connect to the weather service. Please check your internet connection. ({e})"
            logger.error(f"AccuWeather connection error: {e}")
        except Exception as e:
            error_message = f"An unexpected error occurred: {e}"
            logger.error(f"Unexpected error in weather_info: {e}")
            
    return render(request, 'weather.html', {
        'weather_data': weather_data, 
        'searched_city': searched_city, 
        'forecast_data': forecast_data,
        'error_message': error_message
    })

@login_required
def market_prices(request):
    # Comprehensive list of districts/major cities in Maharashtra with Marathi names for searchability
    cities = [
        "Ahmednagar (अहमदनगर)", "Akola (अकोला)", "Amravati (अमरावती)", "Chhatrapati Sambhajinagar (छत्रपती संभाजीनगर )", 
        "Beed (बीड)", "Bhandara (भंडारा)", "Buldhana (बुलढाणा)", "Chandrapur (चंद्रपूर)", "Dhule (धुळे)", 
        "Gadchiroli (गडचिरोली)", "Gondia (गोंदिया)", "Hingoli (हिंगोली)", "Jalgaon (जळगाव)", "Jalna (जालना)", 
        "Kolhapur (कोल्हापूर)", "Latur (लातूर)", "Mumbai (मुंबई)", "Nagpur (नागपूर)", "Nanded (नांदेड)", 
        "Nandurbar (नंदुरबार)", "Nashik (नाशिक)", "Dharashiv (धाराशिव)", "Palghar (पालघर)", 
        "Parbhani (परभणी)", "Pune (पुणे)", "Raigad (रायगड)", "Ratnagiri (रत्नागिरी)", "Sangli (सांगली)", 
        "Satara (सातारा)", "Sindhudurg (सिंधुदुर्ग)", "Solapur (सोलापूर)", "Thane (ठाणे)", "Wardha (वर्धा)", 
        "Washim (वाशिम)", "Yavatmal (यवतमाळ)"
    ]
    
    # Standard commodities list for matching
    standard_commodities = [
        "Wheat", "Rice", "Cotton", "Soybean", "Onion", "Tomato", "Potato", 
        "Maize", "Sugarcane", "Turmeric", "Gram", "Bajra", "Jowar", "Groundnut",
        "Sunflower", "Moong", "Urad", "Ginger", "Garlic", "Chilli"
    ]

    # Hinglish/Marathi to English mapping
    hinglish_map = {
        "tamatar": "Tomato", "pyaz": "Onion", "kanda": "Onion", "aaloo": "Potato", "batata": "Potato",
        "ganna": "Sugarcane", "gehu": "Wheat", "chawal": "Rice", "bhaat": "Rice", "tandul": "Rice",
        "kapas": "Cotton", "kapus": "Cotton", "haldi": "Turmeric", "chana": "Gram", "harbara": "Gram",
        "makka": "Maize", "maka": "Maize", "mung": "Moong", "udid": "Urad", 
        "shengga": "Groundnut", "mungfali": "Groundnut", "shengdana": "Groundnut",
        "bhuimug": "Groundnut", "surajmukhi": "Sunflower", "suryaphool": "Sunflower",
        "bajri": "Bajra", "jwari": "Jowar", "soya": "Soybean", "soyabean": "Soybean",
        "adrak": "Ginger", "ale": "Ginger", "lahsun": "Garlic", "lasun": "Garlic",
        "mirchi": "Chilli", "mirch": "Chilli",
        "कांदा": "Onion", "बटाटा": "Potato", "टोमॅटो": "Tomato", "गहू": "Wheat", "तांदूळ": "Rice", "भात": "Rice",
        "कापूस": "Cotton", "सोयाबीन": "Soybean", "मका": "Maize", "ऊस": "Sugarcane", "हळद": "Turmeric",
        "हरभरा": "Gram", "चणा": "Gram", "बाजरी": "Bajra", "ज्वारी": "Jowar", "भुईमूग": "Groundnut", 
        "शेंगदाणा": "Groundnut", "सूर्यफूल": "Sunflower", "मूग": "Moong", "उडीद": "Urad", "आले": "Ginger",
        "अद्रक": "Ginger", "लसूण": "Garlic", "मिरची": "Chilli"
    }

    response_text = None
    selected_city = None
    commodity = None
    min_price = None
    max_price = None
    avg_price = None
    historical_dates_json = None
    historical_prices_json = None

    if request.method == 'POST':
        # Handle translation requests first
        if request.POST.get('action') == 'translate':
            text_to_translate = request.POST.get('text')
            target_lang = request.POST.get('target_lang', 'hi') # Default to Hindi
            if not text_to_translate:
                 return JsonResponse({'status': 'error', 'message': 'No text provided'})
            
            try:
                # Using Google Translate API (unofficial, might break)
                url = "https://translate.googleapis.com/translate_a/single"
                params = {
                    "client": "gtx",
                    "sl": "en", # Source language is English
                    "tl": target_lang,
                    "dt": "t",
                    "q": text_to_translate
                }
                resp = requests.get(url, params=params)
                if resp.status_code == 200:
                    data = resp.json()
                    translated_text = "".join([item[0] for item in data[0] if item[0]])
                    return JsonResponse({'status': 'success', 'translated_text': translated_text})
                return JsonResponse({'status': 'error', 'message': 'Translation API failed'})
            except Exception as e:
                return JsonResponse({'status': 'error', 'message': str(e)})

        selected_city = request.POST.get('city')
        raw_commodity = request.POST.get('commodity')
        
        if selected_city and raw_commodity:
            # Clean city name (remove Marathi part for the prompt if needed)
            city_name_clean = selected_city.split('(')[0].strip()
            
            # Normalize and correct commodity
            commodity_lower = raw_commodity.lower().strip()
            
            if commodity_lower in hinglish_map:
                commodity = hinglish_map[commodity_lower]
            else:
                # Fuzzy matching for spelling mistakes
                matches = difflib.get_close_matches(raw_commodity, standard_commodities, n=1, cutoff=0.6)
                if matches:
                    commodity = matches[0]
                else:
                    commodity = raw_commodity.title()

            # Web Search Logic
            try:
                search_query = f"{commodity} mandi price in {city_name_clean} per quintal on agmaknet"
                with DDGS() as ddgs:
                    search_results = list(ddgs.text(search_query, max_results=5)) # Increased max_results for more snippets
                
                snippets = " ".join([res.get('body', '') for res in search_results if res.get('body')])
                
                if snippets:
                    # Clean up weird characters and extra spaces
                    snippets = re.sub(r'[^\w\s\.,₹\-$%/:;()]+', ' ', snippets)
                    snippets = re.sub(r'\s+', ' ', snippets).strip()

                    # Extract prices to find min, max, average
                    price_pattern = r'(?:rs\.?|₹|inr|rupees?)\s*([\d,]+(?:\.\d+)?)|([\d,]+(?:\.\d+)?)\s*(?:rs\.?|₹|inr|rupees?)'
                    matches = re.findall(price_pattern, snippets, re.IGNORECASE)
                    
                    prices = []
                    for match in matches:
                        val = match[0] if match[0] else match[1]
                        val = val.replace(',', '')
                        try:
                            p = float(val)
                            if 100 <= p <= 500000:  # Reasonable range for agriculture commodities to exclude dates/small numbers
                                prices.append(p)
                        except ValueError:
                            pass
                    
                    if prices:
                        min_price = min(prices)
                        max_price = max(prices)
                        avg_price = round(sum(prices) / len(prices), 2)

                    if avg_price:
                        # Attempt to fetch actual historical data
                        actual_dates, actual_prices = fetch_historical_prices(commodity, city_name_clean)
                        
                        if actual_dates and actual_prices and len(actual_dates) > 5:
                            historical_dates = actual_dates
                            historical_prices = actual_prices
                        else:
                            # Fallback: Generate mock historical data for the last 30 days
                            historical_dates = []
                            historical_prices = []
                            base_price = avg_price
                            today = timezone.now().date()
                            for i in range(30, -1, -1):
                                date = today - timedelta(days=i)
                                historical_dates.append(date.strftime('%b %d'))
                                # Random fluctuation between -2% and +2%
                                fluctuation = base_price * random.uniform(-0.02, 0.02)
                                base_price = round(base_price + fluctuation, 2)
                                historical_prices.append(base_price)
                            # Ensure the last day matches the current average price
                            historical_prices[-1] = avg_price
                            
                        historical_dates_json = json.dumps(historical_dates)
                        historical_prices_json = json.dumps(historical_prices)

                    # Filter the snippets to extract sentences that contain relevant pricing information
                    sentences = re.split(r'(?<=[.!?]) +', snippets)
                    relevant_sentences = []
                    keywords = ['rs', '₹', 'price', 'quintal', 'rate', 'rupee', 'kg', 'mandi', 'market']
                    
                    for sentence in sentences:
                        if any(keyword in sentence.lower() for keyword in keywords):
                            if sentence not in relevant_sentences:
                                relevant_sentences.append(sentence)
                                
                    if relevant_sentences:
                        response_text = " ".join(relevant_sentences[:5])  # Limit to 5 sentences to keep it concise
                    else:
                        response_text = snippets
                else:
                    response_text = f"No relevant web search results found for {commodity} in {city_name_clean}, Maharashtra."
            except Exception as e:
                logger.error(f"Error in market_prices web search for {commodity} in {city_name_clean}: {e}")
                response_text = f"An error occurred while fetching market prices. Please try again. (Error: {e})"

    return render(request, 'market_prices.html', {
        'cities': cities,
        'response_text': response_text,
        'selected_city': selected_city,
        'commodity': commodity,
        'min_price': min_price,
        'max_price': max_price,
        'avg_price': avg_price,
        'historical_dates': historical_dates_json,
        'historical_prices': historical_prices_json,
    })

@login_required
def sales_history(request):
    # Base queryset for orders containing products from the current farmer
    orders = Order.objects.filter(items__product__farmer=request.user).distinct()

    # Apply filters from GET parameters
    status_filter = request.GET.get('status')
    if status_filter:
        orders = orders.filter(status=status_filter)

    start_date = request.GET.get('start_date')
    if start_date:
        orders = orders.filter(created_at__date__gte=start_date)

    end_date = request.GET.get('end_date')
    if end_date:
        orders = orders.filter(created_at__date__lte=end_date)

    # Annotate with item count, prefetch related data for efficiency, and order.
    # This avoids the N+1 query problem in the template by fetching related
    # user, userprofile, items, and product data in a minimal number of queries.
    orders = orders.select_related('user', 'user__userprofile').prefetch_related(
        Prefetch('items', queryset=OrderItem.objects.select_related('product'))
    ).annotate(
        item_count=Count('items')
    ).order_by('-created_at')

    paginator = Paginator(orders, 15)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'orders': page_obj,
        'status_filter': status_filter,
        'start_date': start_date,
        'end_date': end_date,
    }
    return render(request, 'sales_history.html', context)

@login_required
def manage_order(request, order_id):
    order = get_object_or_404(Order, id=order_id)
    
    if request.method == 'POST':
        action = request.POST.get('action')
        
        if action == 'accept':
            order.status = 'Processing'
            order.save()
            
            msg = f'Your order #{order.id} has been accepted and is now being processed.'
            Notification.objects.create(
                user=order.user,
                order=order,
                message=msg
            )
            
            if order.user.email:
                try:
                    send_mail(
                        f'Order #{order.id} Accepted - Krishi Connect',
                        msg,
                        settings.EMAIL_HOST_USER,
                        [order.user.email],
                        fail_silently=True
                    )
                except Exception:
                    pass
                    
            messages.success(request, f'Order #{order.id} accepted.')
            
        elif action == 'ship':
            order.status = 'Shipped'
            # Generate OTP
            otp = str(random.randint(100000, 999999))
            order.delivery_otp = otp
            order.save()
            
            # Create Notification for Consumer
            notification_message = f'Your order #{order.id} has been shipped. Please provide this OTP to the farmer upon delivery: {otp}'
            Notification.objects.create(
                user=order.user,
                order=order,
                message=notification_message
            )

            # Send OTP to Consumer
            if order.user.email:
                try:
                    send_mail(
                        f'Order #{order.id} Shipped - Delivery OTP',
                        notification_message,
                        settings.EMAIL_HOST_USER,
                        [order.user.email],
                        fail_silently=True
                    )
                except Exception:
                    pass
            messages.success(request, f'Order #{order.id} shipped. OTP sent to consumer.')
            
        elif action == 'deliver':
            entered_otp = request.POST.get('otp')
            if entered_otp == order.delivery_otp:
                order.status = 'Delivered'
                order.save()
                Notification.objects.create(
                    user=order.user,
                    order=order,
                    message=f'Your order #{order.id} has been successfully delivered. Thank you for shopping with us!'
                )
                messages.success(request, f'Order #{order.id} marked as Delivered.')
            else:
                messages.error(request, 'Invalid OTP. Delivery verification failed.')
        
        elif action == 'reject':
            order.status = 'Cancelled'
            order.save()
            
            refund_note = ""
            if order.payment_method == 'Online' and order.transaction_id:
                try:
                    client = razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))
                    client.payment.refund(order.transaction_id, {
                        "amount": int(round(order.total_amount * 100))
                    })
                    order.refund_status = 'Completed'
                    refund_note = " A refund has been processed for your online payment."
                except Exception as e:
                    print(f"Razorpay Refund Error: {e}")
                    order.refund_status = 'Failed'
                    refund_note = f" Refund failed: {str(e)}"
            elif order.payment_method == 'Online':
                 order.refund_status = 'Initiated'
                 refund_note = " A refund has been initiated for your online payment."
            
            order.save()
            
            # Create Notification
            notification_message = f'We regret to inform you that your order #{order.id} has been rejected by the farmer.{refund_note}'
            Notification.objects.create(
                user=order.user,
                order=order,
                message=notification_message
            )
            if order.user.email:
                try:
                    send_mail(
                        f'Order #{order.id} Rejected - Krishi Connect',
                        f'{notification_message}\n\nWe apologize for the inconvenience.\n\nRegards,\nKrishi Connect Team',
                        settings.EMAIL_HOST_USER,
                        [order.user.email],
                        fail_silently=True
                    )
                except Exception:
                    pass
            messages.warning(request, f'Order #{order.id} rejected.')
            
        elif action == 'mark_refunded':
            if order.refund_status == 'Initiated':
                order.refund_status = 'Completed'
                order.save()
                Notification.objects.create(
                    user=order.user,
                    order=order,
                    message=f'Refund for Order #{order.id} has been completed.'
                )
                messages.success(request, f'Order #{order.id} marked as Refunded.')
    
    return redirect(request.META.get('HTTP_REFERER', 'farmer:farmer_dashboard'))

@login_required
def download_sales_report(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="sales_report.csv"'

    writer = csv.writer(response)
    writer.writerow(['Order ID', 'Date', 'Product', 'Consumer', 'Quantity (kg)', 'Price (INR)', 'Total (INR)', 'Status'])

    # Start with the base queryset
    sales_items = OrderItem.objects.filter(product__farmer=request.user).select_related('order', 'product', 'order__user')

    # Apply filters from GET parameters
    status_filter = request.GET.get('status')
    if status_filter:
        sales_items = sales_items.filter(order__status=status_filter)

    start_date = request.GET.get('start_date')
    if start_date:
        sales_items = sales_items.filter(order__created_at__date__gte=start_date)

    end_date = request.GET.get('end_date')
    if end_date:
        sales_items = sales_items.filter(order__created_at__date__lte=end_date)
    
    sales_items = sales_items.order_by('-order__created_at')

    for item in sales_items:
        consumer_name = item.order.user.get_full_name() or item.order.user.username
        total = item.price * item.quantity
        writer.writerow([
            item.order.id,
            item.order.created_at.strftime('%Y-%m-%d %H:%M'),
            item.product.name,
            consumer_name,
            item.quantity,
            item.price,
            total,
            item.order.status
        ])

    return response

@login_required
def plant_disease_prediction(request):
    result = {}
    uploaded_image_data = None
    language = 'en'

    if request.method == 'POST':
        if request.POST.get('action') == 'translate':
            text_to_translate = request.POST.get('text')
            target_lang = request.POST.get('target_lang', 'hi')
            if not text_to_translate:
                 return JsonResponse({'status': 'error', 'message': 'No text provided'})
            
            try:
                url = "https://translate.googleapis.com/translate_a/single"
                params = {
                    "client": "gtx",
                    "sl": "en",
                    "tl": target_lang,
                    "dt": "t",
                    "q": text_to_translate
                }
                resp = requests.get(url, params=params)
                if resp.status_code == 200:
                    data = resp.json()
                    # data[0] contains the translations. Each element is [translated, original, ...]
                    translated_text = "".join([item[0] for item in data[0] if item[0]])
                    return JsonResponse({'status': 'success', 'translated_text': translated_text})
                return JsonResponse({'status': 'error', 'message': 'Translation API failed'})
            except Exception as e:
                return JsonResponse({'status': 'error', 'message': str(e)})

        image = request.FILES.get('image')
        # Use the API Key from config
        api_key = API_KEY.strip()
        language = request.POST.get('language', 'en')

        headers = {
            "Api-Key": api_key,
            "Content-Type": "application/json"
        }
        try:
            if image:
                image_bytes = image.read()
                # Convert image to base64 for API and for re-displaying in template
                image_data = base64.b64encode(image_bytes).decode('utf-8')
                uploaded_image_data = f"data:{image.content_type};base64,{image_data}"

                payload = {
                    "images": [image_data],
                    "similar_images": True
                }
                
                # Call Identification API
                ident_url = "https://plant.id/api/v3/identification"
                ident_params = {
                    "details": "common_names,taxonomy,description,url",
                    "language": "en"
                }
                ident_response = requests.post(ident_url, json=payload, headers=headers, params=ident_params)

                health_url = "https://plant.id/api/v3/health_assessment"
                health_params = {
                    "details": "local_name,description,url,treatment,cause",
                    "language": language
                }
                health_response = requests.post(health_url, json=payload, headers=headers, params=health_params)

                usage_url = "https://plant.id/api/v3/usage"
                usage_response = requests.get(usage_url, headers=headers)
                usage_stats = usage_response.json() if usage_response.status_code == 200 else None
                if usage_stats:
                    print(f"Model Usage: {usage_stats}")

                if ident_response.status_code == 429 or health_response.status_code == 429:
                    result = {
                        "status": "error",
                        "message": "Daily Model usage limit exceeded. Please try again later."
                    }
                elif ident_response.status_code == 201 and health_response.status_code == 201:
                    # Create history entry
                    history_entry = PredictionHistory(farmer=request.user)
                    history_entry.image.save(image.name, ContentFile(image_bytes), save=False)
                    
                    # Process Identification
                    ident_data = ident_response.json()
                    classification = ident_data.get("result", {}).get("classification", {})
                    if classification.get("suggestions"):
                        top_plant = classification["suggestions"][0]
                        plant_details = top_plant.get("details", {})
                        
                        plant_description = plant_details.get("description")
                        if isinstance(plant_description, dict):
                            plant_description = plant_description.get("value")
                        
                        # Determine display name (prefer first common name if available)
                        common_names = [n for n in (plant_details.get("common_names") or []) if n]
                        plant_display_name = common_names[0] if common_names else top_plant.get("name")

                        # Save to model instance
                        history_entry.plant_name = plant_display_name
                        history_entry.plant_probability = top_plant.get('probability', 0) * 100
                        history_entry.plant_common_names = ", ".join(str(name) for name in common_names)
                        history_entry.plant_description = plant_description
                        history_entry.plant_url = plant_details.get("url")

                        result["plant"] = {
                            "name": plant_display_name,
                            "common_names": common_names,
                            "description": plant_description,
                            "url": plant_details.get("url")
                        }

                    # Process Health
                    health_data = health_response.json()
                    health_result = health_data.get("result", {})
                    is_healthy = health_result.get("is_healthy", {})
                    history_entry.is_healthy = is_healthy.get('binary')
                    history_entry.health_probability = is_healthy.get('probability', 0) * 100

                    result["health"] = {
                        "is_healthy": history_entry.is_healthy,
                        "probability": f"{history_entry.health_probability:.2f}%"
                    }

                    if not result["health"]["is_healthy"]:
                        diseases = health_result.get("disease", {}).get("suggestions", [])
                        if diseases:
                            top_disease = diseases[0]
                            disease_details = top_disease.get("details", {})
                            disease_desc = disease_details.get("description")
                            if isinstance(disease_desc, dict):
                                disease_desc = disease_desc.get("value")
                            
                            # Determine disease display name (prefer local_name)
                            disease_local_name = disease_details.get("local_name")
                            disease_display_name = disease_local_name if disease_local_name and disease_local_name.strip() else top_disease.get("name")

                            history_entry.disease_name = disease_display_name
                            history_entry.disease_probability = top_disease.get('probability', 0) * 100
                            history_entry.disease_description = disease_desc
                            history_entry.disease_treatment = disease_details.get("treatment", {})

                            result["disease"] = {
                                "name": history_entry.disease_name,
                                "probability": f"{history_entry.disease_probability:.2f}%",
                                "description": disease_desc,
                                "treatment": disease_details.get("treatment", {})}
                    result["status"] = "success"
                    if usage_stats:
                        result["usage"] = usage_stats
                else:
                    # General error handling
                    result = {
                        "status": "error",
                        "message": f"API Error: Identification({ident_response.status_code}) / Health({health_response.status_code})"
                    }
            else:
                result = {
                    "status": "error",
                    "message": "Please upload an image for analysis."
                }
        except requests.exceptions.RequestException as e:
            result = {
                "status": "error",
                "message": f"Connection failed: {str(e)}"
            }

    return render(request, 'disease_prediction.html', {'result': result, 'uploaded_image': uploaded_image_data, 'selected_language': language})

@login_required
def prediction_history(request):
    history = PredictionHistory.objects.filter(farmer=request.user)
    history_list = PredictionHistory.objects.filter(farmer=request.user)
    paginator = Paginator(history_list, 10)  # Show 10 items per page
    page_number = request.GET.get('page')
    history = paginator.get_page(page_number)
    return render(request, 'prediction_history.html', {'history': history})

@login_required
def followers_list(request):
    if not hasattr(request.user, 'userprofile') or request.user.userprofile.user_type != 'farmer':
        messages.error(request, "You are not authorized to view this page.")
        return redirect('home')

    farmer_profile = request.user.userprofile
    followers = farmer_profile.followers.all().select_related('userprofile')

    if request.method == 'POST':
        message_text = request.POST.get('message')
        if message_text:
            # Create notifications in a batch
            notifications_to_create = [
                Notification(
                    user=follower,
                    message=f"A message from farmer {request.user.get_full_name() or request.user.username}: {message_text}"
                )
                for follower in followers
            ]
            if notifications_to_create:
                Notification.objects.bulk_create(notifications_to_create)
                messages.success(request, f'Broadcast message sent to {len(notifications_to_create)} followers!')
            else:
                messages.warning(request, 'You have no followers to send a message to.')
        else:
            messages.error(request, 'Message cannot be empty.')
        return redirect('farmer:followers_list')

    paginator = Paginator(followers, 10)  # 10 followers per page
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    return render(request, 'farmer_followers.html', {'followers_page': page_obj})

def reply_to_consumer(request):
    if request.method == 'POST':
        try:
            consumer_id = request.POST.get('consumer_id')
            reply_message = request.POST.get('message')
            original_notification_id = request.POST.get('notification_id')

            if not consumer_id or not reply_message:
                messages.error(request, "Missing information to send reply.")
                return redirect(request.META.get('HTTP_REFERER', 'farmer:farmer_dashboard'))

            consumer = get_object_or_404(User, id=consumer_id)
            
            # Prevent the farmer from replying to themselves if data gets corrupted
            if consumer == request.user:
                messages.error(request, "You cannot send a reply to yourself.")
                return redirect(request.META.get('HTTP_REFERER', 'farmer:farmer_dashboard'))
            
            Notification.objects.create(
                user=consumer,
                sender=request.user,
                message=f"Reply from {request.user.get_full_name() or request.user.username}: {reply_message}"
            )

            # Mark the original notification as read
            try:
                original_notification = Notification.objects.get(id=original_notification_id, user=request.user)
                # Delete the original inquiry so it disappears from the farmer's notification list
                original_notification.delete()
            except Notification.DoesNotExist:
                pass # Not critical if it fails

            messages.success(request, f"Reply sent to {consumer.get_full_name() or consumer.username}.")
        except Exception as e:
            messages.error(request, f"Error sending reply: {e}")
        
        return redirect(request.META.get('HTTP_REFERER', 'farmer:farmer_dashboard'))
    
    return redirect('farmer:farmer_dashboard')

@login_required
def govt_schemes(request):
    if request.method == 'POST':
        if request.POST.get('action') == 'translate':
            text_to_translate = request.POST.get('text')
            target_lang = request.POST.get('target_lang', 'hi') 
            if not text_to_translate:
                 return JsonResponse({'status': 'error', 'message': 'No text provided'})
            try:
                url = "https://translate.googleapis.com/translate_a/single"
                params = {
                    "client": "gtx",
                    "sl": "en",
                    "tl": target_lang,
                    "dt": "t",
                    "q": text_to_translate
                }
                resp = requests.get(url, params=params)
                if resp.status_code == 200:
                    data = resp.json()
                    # data[0] contains the translations. Each element is [translated, original, ...]
                    translated_text = "".join([item[0] for item in data[0] if item[0]])
                    return JsonResponse({'status': 'success', 'translated_text': translated_text})
                return JsonResponse({'status': 'error', 'message': 'Translation API failed'})
            except Exception as e:
                return JsonResponse({'status': 'error', 'message': str(e)})

    schemes = GovernmentScheme.objects.all().order_by('-added_on')
    return render(request, 'govt_schemes.html', {'schemes': schemes})