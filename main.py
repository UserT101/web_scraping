import pandas as pd
import requests # for making requests to HTML pages
from requests.exceptions import RequestException
from bs4 import BeautifulSoup # pulling data from pages
from Wappalyzer import Wappalyzer, WebPage
import csv 
import concurrent.futures
import urllib3
import os

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
INPUT_FILE = 'websitesFile.parquet'; 
OUTPUT_FILE = 'results.csv' # bind the outputs to a csv file
MAX_THREADS = 8
TIMEOUT = 10 # max no of sec to wait for website
wappanalyzer = Wappalyzer.latest() 

def extract_proof_from_header(headers, html):
    proofs = []
    # check http headers
    server_header = headers.get('Server')
    if server_header:
        proofs.append(f"server: {server_header}") # web server type
        
    x_powered_by = headers.get('X-Powered-By')
    if x_powered_by:
        proofs.append(f"X-Powered-By: {x_powered_by}")
        
    via_header = headers.get('Via')
    if via_header:
        proofs.append(f"Via: {via_header}") # tracks the request
    # check meta tags
    if html:
        soup = BeautifulSoup(html, 'html.parser')
        generator_meta = soup.find('meta', attrs={'name': 'generator'})
        if generator_meta and generator_meta.get('content'):
            proofs.append(f"Meta generator: {generator_meta.get('content')}")
    return " | ".join(proofs) if proofs else "Could find out only using headers"

def scan_domain(domain): 
    domain = str(domain).strip()
    url = f"https://{domain}"
    result = {
        'domain' : domain,
        'scanned_url' : url, 
        'status' : 'Success',
        'technologies_found' : None, 
        'technology_count' : 0,
        'proof_extracted' : None,
    }
    try:
        response = requests.get( # fetch the website
            url, 
            timeout=TIMEOUT,
            verify=False, 
            headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        )
        response.raise_for_status()
        webpage = WebPage.new_from_response(response)
        technologies = wappanalyzer.analyze(webpage)

        if technologies :
            result['technologies_found'] = ", ".join(technologies)
            result['technology_count'] = len(technologies)
        else :
            result['technologies_found'] = ""
        result['proof_extracted'] = extract_proof_from_header(response.headers, response.text)
    except RequestException as e:
        # try http is https fails:
        if url.startswith('https'):
            try:
                url = f"http://{domain}"
                response = requests.get(url, timeout=TIMEOUT, verify=False, headers={'User-Agent': 'Mozilla/5.0'})
                webpage = WebPage.new_from_response(response)
                technologies = wappanalyzer.analyze(webpage)
                
                if technologies:
                    result['technologies_found'] = ", ".join(technologies)
                    result['technology_count'] = len(technologies)
                else:
                    result['technologies_found'] = ""
                result['proof_extracted'] = extract_proof_from_header(response.headers, response.text)
            except Exception as fallback_e:
                    result['status'] = f"Failed: {str(fallback_e).splitlines()[0]}"
        else:
            result['status'] = f"Failed: {str(e).splitlines()[0]}"
    return result

def main():
    if not os.path.exists(INPUT_FILE):
        print(f"Error: cannot find '{INPUT_FILE}'")
        return
    data = pd.read_parquet(INPUT_FILE)
    domain_col = data.columns[0]
    domains_to_scan = data[domain_col].dropna().unique().tolist()
    total_technologies = 0
    print(f"Found {len(domains_to_scan)} unique domains")

    results = []

    # parallel programming with up to 8 threads(workers)
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_THREADS) as executor:
        future_to_domain = {executor.submit(scan_domain, d) : d for d in domains_to_scan}

        # process results
        for i, future in enumerate(concurrent.futures.as_completed(future_to_domain), 1):
            scan_result = future.result()
            results.append(scan_result)
            total_technologies += scan_result['technology_count']
            # print data to console
            if scan_result['status'] == 'Success':
                print(f"[{i}/{len(domains_to_scan)}] correct {scan_result['domain']} -> {scan_result['technology_count']} tech found")
            else:
                print(f"[{i}/{len(domains_to_scan)}] wrong {scan_result['domain']} -> {scan_result['status'][:50]}")

    with open(OUTPUT_FILE, 'w', newline='', encoding='utf-8') as csvfile:
        fieldnames = ['domain', 'scanned_url', 'status', 'technology_count', 'technologies_found', 'proof_extracted']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        
        writer.writeheader()
        writer.writerows(results)
        print("Successfully wrote to file!")
        print(f"found {total_technologies} technologies!")

if __name__ == '__main__':
    main()
