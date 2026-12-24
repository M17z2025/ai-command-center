import sqlite3
import json
import sys
from datetime import datetime, timezone

def main(db_path):
    """
    CLI for read-only development watchdog stall diagnostics.
    """
    
    # Validate database path
    if not db_path or not db_path.strip():
        print("Error: Database path is required.")
        return 1
    
    # Connect with read-only URI and timeout
    try:
        conn = sqlite3.connect(f"{db_path}", timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA cache_size=10000")
        
        # Get latest runner_cycles
        cursor = conn.cursor()
        cursor.execute("""
            SELECT created_at, heartbeat_at, completed_at, status, stage, last_hour_status_counts
            FROM runner_cycles
            ORDER BY created_at DESC
            LIMIT 1
        "")
        row = cursor.fetchone()
        
        if row is None:
            print("Error: No runner_cycles found in database.")
            return 1
        
        # Extract values
        created_at = row[0]
        heartbeat_at = row[1]
        completed_at = row[2]
        status = row[3]
        stage = row[4]
        last_hour_status_counts = row[5]
        
        # Convert to UTC and calculate age
        created_at_utc = created_at.replace(tzinfo=timezone.utc)
        age_seconds = (datetime.utcnow() - created_at_utc).total_seconds()
        
        # Parse status counts
        try:
            counts = json.loads(last_hour_status_counts)
            idle_cycles = counts.get('IDLE', 0)
            running_cycles = counts.get('RUNNING', 0)
            
            # Check for sustained idle
            if idle_cycles >= 50 and status != 'RUNNING':
                print("Error: Sustained idle cycles detected.")
                return 1
            
            # Check for stale heartbeats
            if heartbeat_at and (datetime.utcnow() - heartbeat_at.replace(tzinfo=timezone.utc)).total_seconds() > 600:
                print("Error: Stale heartbeat detected.")
                return 1
            
            # Check for valid status
            if status not in ['RUNNING', 'COMPLETED', 'FAILED']:
                print(f"Error: Invalid status '{status}'")
                return 1
            
        except json.JSONDecodeError:
            print("Error: Invalid JSON format in last_hour_status_counts.")
            return 1
        
        # Generate JSON summary
        summary = {
            "created_at": created_at.isoformat() + "Z",
            "heartbeat_at": heartbeat_at.isoformat() + "Z" if heartbeat_at else None,
            "completed_at": completed_at.isoformat() + "Z" if completed_at else None,
            "status": status,
            "stage": stage,
            "last_hour_status_counts": last_hour_status_counts,
            "age_seconds": age_seconds,
            "is_sustained_idle": idle_cycles >= 50,
            "is_stale_heartbeat": (heartbeat_at and (datetime.utcnow() - heartbeat_at.replace(tzinfo=timezone.utc)).total_seconds() > 600)
        }
        
        print(json.dumps(summary, indent=2))
        return 0
    
    except sqlite3.Error as e:
        print(f"Error connecting to database: {e}")
        return 1
    
    except Exception as e:
        print(f"Unexpected error: {e}")
        return 1

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python scripts/watchdog <database_path>")
        sys.exit(1)
    
    exit_code = main(sys.argv[1])
    sys.exit(exit_code)
