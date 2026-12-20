PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS games(
 game_id TEXT PRIMARY KEY, nba_id TEXT, day TEXT NOT NULL, tip_utc TEXT NOT NULL,
 home TEXT,away TEXT, status TEXT, hp INTEGER,ap INTEGER,ended_at TEXT,
 home_coach TEXT,away_coach TEXT, fetched_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS by_day ON games(day,tip_utc);
CREATE TABLE IF NOT EXISTS player_games(
 game_id TEXT REFERENCES games, pid TEXT,team TEXT,name TEXT,pos TEXT,starter INT,minutes REAL,
 pts INT,fg INT,fga INT,three INT,tpa INT,ft INT,fta INT,orb INT,drb INT,ast INT,tov INT,stl INT,blk INT,pf INT,pm INT,
 fetched_at TEXT NOT NULL, PRIMARY KEY(game_id,pid));
CREATE TABLE IF NOT EXISTS shots(
 game_id TEXT REFERENCES games,seq INT,pid TEXT,team TEXT,x REAL,y REAL,zone INT,made INT,
 assist TEXT,elapsed REAL,margin INT,transition_play INT, fetched_at TEXT NOT NULL, PRIMARY KEY(game_id,seq));
CREATE TABLE IF NOT EXISTS stints(
 game_id TEXT REFERENCES games, start REAL,stop REAL,home5 TEXT,away5 TEXT,hposs REAL,aposs REAL,hp INT,ap INT,margin INT,
 fetched_at TEXT NOT NULL, PRIMARY KEY(game_id,start));
CREATE TABLE IF NOT EXISTS fouls(game_id TEXT REFERENCES games,seq INT,team TEXT,remaining REAL,deficit INT,kind TEXT,fetched_at TEXT NOT NULL,PRIMARY KEY(game_id,seq));
CREATE TABLE IF NOT EXISTS injury_snapshots(team TEXT,pid TEXT,name TEXT,status TEXT,note TEXT,fetched_at TEXT NOT NULL,PRIMARY KEY(team,name,fetched_at));
CREATE TABLE IF NOT EXISTS rosters(team TEXT,pid TEXT,name TEXT,pos TEXT,age REAL,depth INT,coach TEXT,fetched_at TEXT NOT NULL,PRIMARY KEY(team,pid,fetched_at));
CREATE INDEX IF NOT EXISTS roster_date ON rosters(team,fetched_at);
CREATE TABLE IF NOT EXISTS referee_assignments(game_id TEXT REFERENCES games,chief TEXT,second TEXT,third TEXT,source TEXT,fetched_at TEXT NOT NULL,PRIMARY KEY(game_id,fetched_at));
CREATE TABLE IF NOT EXISTS line_snapshots(
 id INTEGER PRIMARY KEY,game_id TEXT REFERENCES games,source TEXT,kind TEXT,spread REAL,total REAL,home_ml REAL,away_ml REAL,
 home_odds REAL,away_odds REAL,over_odds REAL,under_odds REAL,fetched_at TEXT NOT NULL,UNIQUE(game_id,source,kind,fetched_at));
CREATE TABLE IF NOT EXISTS results(game_id TEXT PRIMARY KEY REFERENCES games,hp INT,ap INT,stats TEXT,fetched_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS model_versions(
 version TEXT PRIMARY KEY,params TEXT,git_commit TEXT,created_at TEXT,reason TEXT,fetched_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS predictions(
 id INTEGER PRIMARY KEY,game_id TEXT REFERENCES games,model_version TEXT REFERENCES model_versions,run_type TEXT CHECK(run_type IN ('main','refresh')),
 created_at TEXT,locked INT DEFAULT 0,pure TEXT,blend TEXT,line_id INT REFERENCES line_snapshots,open_id INT REFERENCES line_snapshots,
 context TEXT,fetched_at TEXT NOT NULL,UNIQUE(game_id,run_type));
CREATE TRIGGER IF NOT EXISTS freeze BEFORE UPDATE ON predictions WHEN OLD.locked=1
 BEGIN SELECT RAISE(ABORT,'locked prediction'); END;
CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON predictions WHEN OLD.locked=1
 BEGIN SELECT RAISE(ABORT,'locked prediction'); END;
CREATE TRIGGER IF NOT EXISTS no_late BEFORE INSERT ON predictions WHEN EXISTS(
 SELECT 1 FROM games WHERE game_id=NEW.game_id AND (status!='scheduled' OR tip_utc<=NEW.created_at))
 BEGIN SELECT RAISE(ABORT,'game started'); END;
CREATE TRIGGER IF NOT EXISTS status_lock AFTER UPDATE ON games WHEN NEW.status!='scheduled'
 BEGIN UPDATE predictions SET locked=1 WHERE game_id=NEW.game_id AND locked=0; END;
CREATE TABLE IF NOT EXISTS calibration_runs(day TEXT PRIMARY KEY,n INT,metrics TEXT,changes TEXT,version TEXT,fetched_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS paper_bets(
 game_id TEXT REFERENCES games,market TEXT,pick TEXT,line REAL,odds REAL,stake REAL,gap REAL,outcome TEXT,net REAL,fetched_at TEXT NOT NULL,PRIMARY KEY(game_id,market));
CREATE TABLE IF NOT EXISTS sync_log(source TEXT,detail TEXT,fetched_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tracking(team TEXT,stats TEXT,fetched_at TEXT NOT NULL,PRIMARY KEY(team,fetched_at));
CREATE TABLE IF NOT EXISTS tasks(day TEXT,kind TEXT,detail TEXT,fetched_at TEXT NOT NULL,PRIMARY KEY(day,kind,fetched_at));
PRAGMA user_version=2;
