import csv
import requests
import json
import base64
import time
import hashlib
import jwt 
import getpass
import os

# ==========================================
# DEFAULT SETTINGS (Put your team defaults here)
# ==========================================
DEFAULT_JIRA_BASE_URL = "https://your-domain.atlassian.net"
DEFAULT_JIRA_PROJECT_KEY = "PROJECTKEY"
DEFAULT_JIRA_EMAIL = ""
DEFAULT_JIRA_TOKEN = ""

DEFAULT_Z_ACCESS_KEY = ""
DEFAULT_Z_SECRET_KEY = ""
DEFAULT_Z_ACCOUNT_ID = ""

COMPONENT_NAME = "Functional"
TEST_TYPE = "Functional"
# ==========================================

def get_jira_project_id(base_url, project_key, email, token):
    url = f"{base_url}/rest/api/2/project/{project_key}"
    auth = base64.b64encode(f"{email}:{token}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}"}
    
    response = requests.get(url, headers=headers)
    if response.status_code == 200:
        return response.json().get('id')
    else:
        print(f"Error fetching project ID for {project_key}: {response.text}")
        return None

def create_jira_issue(name, objective, precondition, labels, base_url, project_key, email, token):
    url = f"{base_url}/rest/api/2/issue"
    auth = base64.b64encode(f"{email}:{token}".encode()).decode()
    
    headers = {
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "fields": {
            "project": {"key": project_key},
            "summary": name,
            "description": f"Objective:\n{objective}\n\nPrecondition:\n{precondition}",
            "issuetype": {"name": "Test"},
            "labels": [lbl.strip() for lbl in labels.split(',') if lbl.strip()]
        }
    }
    
    if COMPONENT_NAME:
        payload["fields"]["components"] = [{"name": COMPONENT_NAME}]
        
    if TEST_TYPE:
        payload["fields"]["customfield_11336"] = {"value": TEST_TYPE}
    
    response = requests.post(url, headers=headers, data=json.dumps(payload))
    if response.status_code == 201:
        issue = response.json()
        return issue['id'], issue['key']
    else:
        print(f"Failed to create Jira Issue '{name[:30]}...': {response.text}")
        return None, None

def generate_zephyr_token(method, uri, account_id, access_key, secret_key, query_string=""):
    canonical_request = f"{method}&{uri}&{query_string}"
    qsh = hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()
    
    payload = {
        'sub': account_id,
        'qsh': qsh,
        'iss': access_key,
        'iat': int(time.time()),
        'exp': int(time.time()) + 3600
    }
    
    return jwt.encode(payload, secret_key, algorithm='HS256')

def create_test_step(issue_id, project_id, step_text, test_data, expected_result, account_id, access_key, secret_key):
    zephyr_base_url = "https://prod-api.zephyr4jiracloud.com/connect"
    uri = f"/public/rest/api/1.0/teststep/{issue_id}"
    query_string = f"projectId={project_id}"
    
    token = generate_zephyr_token("POST", uri, account_id, access_key, secret_key, query_string)
    
    url = f"{zephyr_base_url}{uri}?{query_string}"
    headers = {
        "Authorization": f"JWT {token}",
        "Content-Type": "application/json",
        "zapiAccessKey": access_key
    }
    
    payload = {
        "step": step_text,
        "data": test_data,
        "result": expected_result
    }
    
    response = requests.post(url, headers=headers, data=json.dumps(payload))
    if response.status_code == 200:
        print(f"  Added Test Step to Issue {issue_id}")
    else:
        print(f"  Failed to add Test Step: {response.text}")

def main():
    print("==================================================================")
    print("                Zephyr Squad CSV Importer (Auto)                  ")
    print("==================================================================\n")
    print("Welcome! By default, test cases will be created using the default")
    print("credentials in the script. If you just press ENTER on the prompts")
    print("below, it will use those defaults automatically.\n")
    print("If you wish to create test cases under your OWN name, you can")
    print("generate your Jira API Token here: https://id.atlassian.com/manage-profile/security/api-tokens")
    print("and get your Zephyr API keys from the Zephyr Squad page in Jira.\n")
    print("------------------------------------------------------------------")
    
    # Prompt logic with fallback to defaults
    jira_email = input(f"Jira Email (Press Enter for default: {DEFAULT_JIRA_EMAIL}): ").strip() or DEFAULT_JIRA_EMAIL
    jira_token = getpass.getpass("Jira API Token (Press Enter for default): ").strip() or DEFAULT_JIRA_TOKEN
    
    z_access_key = input("Zephyr Access Key (Press Enter for default): ").strip() or DEFAULT_Z_ACCESS_KEY
    z_secret_key = getpass.getpass("Zephyr Secret Key (Press Enter for default): ").strip() or DEFAULT_Z_SECRET_KEY
    z_account_id = input(f"Zephyr Account ID (Press Enter for default: {DEFAULT_Z_ACCOUNT_ID[:8]}...): ").strip() or DEFAULT_Z_ACCOUNT_ID
    
    print("\n------------------------------------------------------------------")
    
    jira_project = ""
    while not jira_project:
        jira_project = input("Jira Project Key (e.g., EPSNG, SQUEM) [Mandatory]: ").strip().upper()
        if not jira_project:
            print("Error: You must provide a Project Key to continue.")
    
    # Automatically look for any .csv file in the same folder
    import glob
    script_dir = os.path.dirname(os.path.abspath(__file__))
    csv_files = glob.glob(os.path.join(script_dir, "*.csv"))
    
    if not csv_files:
        print("\nError: I could not find any .csv files in this folder!")
        print("Please place your CSV file in the exact same folder as this script and run it again.")
        input("\nPress Enter to exit...")
        return
        
    csv_file = csv_files[0]
        
    print(f"\n[INFO] Fetching Numeric Project ID for {jira_project}...")
    project_numeric_id = get_jira_project_id(DEFAULT_JIRA_BASE_URL, jira_project, jira_email, jira_token)
    if not project_numeric_id:
        print("Cannot proceed without a valid Project ID. Check your Jira keys and Project Key.")
        input("\nPress Enter to exit...")
        return
        
    print(f"Starting import from {csv_file} into {jira_project} (ID: {project_numeric_id})...")
    
    success_count = 0
    created_links = []
    with open(csv_file, mode='r', encoding='utf-8') as file:
        reader = csv.DictReader(file)
        def get_val(row, possible_names):
            clean_row = {k.strip().lower(): v for k, v in row.items() if k}
            for name in possible_names:
                if name.lower() in clean_row:
                    return clean_row[name.lower()]
            return ''

        for row in reader:
            name = get_val(row, ['name', 'test case', 'title', 'summary', 'test case description', 'scenario', 'test case name', 'test scenario', 'test case title', 'subject', 'issue summary'])
            if not name.strip():
                continue 
                
            objective = get_val(row, ['objective', 'description', 'goal', 'purpose', 'test objective', 'details', 'test description', 'what to test'])
            precondition = get_val(row, ['precondition', 'pre-condition', 'preconditions', 'prerequisites', 'pre-requisites', 'setup', 'initial state'])
            labels = get_val(row, ['labels', 'tags', 'keywords', 'label', 'tag'])
            
            step = get_val(row, ['step', 'steps', 'test step', 'test steps', 'action', 'actions', 'execution steps', 'procedure', 'how to test'])
            test_data = get_val(row, ['test data', 'data', 'input', 'inputs', 'input data'])
            expected_result = get_val(row, ['expected result', 'expected results', 'result', 'results', 'expected', 'outcome', 'expected outcome', 'behavior', 'expected behavior'])
            
            issue_id, issue_key = create_jira_issue(
                name, objective, precondition, labels,
                DEFAULT_JIRA_BASE_URL, jira_project, jira_email, jira_token
            )
            
            if issue_id:
                issue_url = f"{DEFAULT_JIRA_BASE_URL}/browse/{issue_key}"
                print(f"[{success_count+1}] Created Jira Issue: {issue_url}")
                created_links.append(issue_url)
                
                create_test_step(
                    issue_id, project_numeric_id, step, test_data, expected_result,
                    z_account_id, z_access_key, z_secret_key
                )
                success_count += 1
                
            time.sleep(1)
            
    if created_links:
        output_file = os.path.join(script_dir, f"Created_Jira_Links_{jira_project}.txt")
        with open(output_file, 'w') as f:
            f.write("\n".join(created_links))
        print(f"\nSaved all {len(created_links)} Jira test case links to: {output_file}")
        
    print(f"\nUpload Complete! Successfully imported {success_count} test cases.")
    input("\nPress Enter to exit...")

if __name__ == "__main__":
    main()
