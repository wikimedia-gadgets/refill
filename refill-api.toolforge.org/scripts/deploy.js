#!/usr/bin/env node
/*
 * Deploys the ReFill back end to Toolforge:
 *   1. Warn if git is not on an up-to-date master branch
 *   2. Optionally build the target Python virtual environment with Docker
 *   3. SSH into login.toolforge.org and `become` the tool account
 *   4. Upload the files and restart the webservice and worker
 *   5. Optionally recreate Redis, the worker, and their settings
 *
 * Usage: node scripts/deploy.js [--pip-install] [--reupload-venv] [--rebuild-redis-and-workers]
 *
 * Requires Node 18+, Git, the OpenSSH client (ssh), and tar on your PATH. Docker Compose is required for --pip-install.
 * Credentials are read from scripts/credentials.txt (copy scripts/credentials.example.txt).
 * See https://wikitech.wikimedia.org/wiki/Help:Toolforge/Quickstart#Log_in_to_Toolforge
 */
/* eslint-disable n/no-process-exit, security/detect-non-literal-fs-filename */
'use strict';

const fs = require( 'fs' );
const os = require( 'os' );
const path = require( 'path' );
const readline = require( 'readline' );
const zlib = require( 'zlib' );
const { spawn, spawnSync } = require( 'child_process' );

class Deploy {
	constructor() {
		this.args = new Set( process.argv.slice( 2 ) );
		this.pipInstall = this.args.has( '--pip-install' );
		this.reuploadVenv = this.args.has( '--reupload-venv' );
		this.rebuildRedisAndWorkers = this.args.has( '--rebuild-redis-and-workers' );
		this.apiDir = path.resolve( __dirname, '..' );
		this.credentialsPath = path.join( __dirname, 'credentials.txt' );
		this.protectedDirectories = [ '.kube', '.toolskube', 'logs' ];
		this.protectedFiles = [ '.bash_history', '.bash_logout', '.bashrc', '.profile', 'replica.my.cnf' ];
		this.sshEnv = process.env;
		this.askpass = null;
		this.keyCopyDir = null;
	}

	async execute() {
		for ( const arg of this.args ) {
			if ( arg !== '--pip-install' && arg !== '--reupload-venv' && arg !== '--rebuild-redis-and-workers' ) {
				this.fail( `Unknown option: ${ arg }` );
			}
		}
		await this.checkGitState();
		const creds = this.loadCredentials();
		const archiveDir = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-deploy-' ) );
		try {
			const archivePath = path.join( archiveDir, 'deploy.tar' );
			await this.setupPassphrase();
			console.log( 'SSH passphrase captured. Preparing the Toolforge connection.' );
			console.log( 'Checking SSH key permissions...' );
			this.secureKeyIfNeeded( creds );
			if ( this.pipInstall || this.reuploadVenv ) {
				this.preparePythonDependencies( creds, this.pipInstall );
			}
			if ( this.pipInstall && !this.reuploadVenv ) {
				console.log( 'The rebuilt local environment will not be uploaded without --reupload-venv.' );
			}
			this.createArchive( this.apiDir, archivePath, this.reuploadVenv );
			console.warn( 'Warning: uploaded files, including untracked files, may be publicly readable on Toolforge.' );
			const archiveSize = fs.statSync( archivePath ).size;
			console.log( `Deployment archive ready: ${ ( archiveSize / 1024 / 1024 ).toFixed( 2 ) } MiB.` );
			console.log( 'Connecting to Toolforge; the archive will be streamed after the remote checks.' );
			const command = this.toolforgeDeploymentCommand( creds.TOOLFORGE_TOOL_NAME, creds.TOOLFORGE_WEBSERVICE_TYPE, this.rebuildRedisAndWorkers, this.reuploadVenv );
			await this.remote( creds, command, fs.createReadStream( archivePath ), archiveSize );
			console.log( '\nBack-end deployment completed successfully.' );
		} finally {
			if ( this.askpass ) {
				this.askpass.cleanup();
			}
			if ( this.keyCopyDir ) {
				fs.rmSync( this.keyCopyDir, { recursive: true, force: true } );
			}
			fs.rmSync( archiveDir, { recursive: true, force: true } );
		}
	}

	fail( message ) {
		throw new Error( message );
	}

	// Warns before deploying code that is not the latest master, and asks whether to continue after each warning.
	async checkGitState( runGit = this.runGit.bind( this ), confirm = this.confirm.bind( this ) ) {
		for ( const warning of this.gitWarnings( runGit ) ) {
			if ( !await confirm( `Warning: ${ warning }. Continue? y/n ` ) ) {
				this.fail( 'Deployment cancelled.' );
			}
		}
	}

	runGit( args ) {
		const result = spawnSync( 'git', args, { cwd: this.apiDir, encoding: 'utf8' } );
		return { ok: !result.error && result.status === 0, stdout: ( result.stdout || '' ).trim() };
	}

	gitWarnings( runGit ) {
		const warnings = [];
		const branch = runGit( [ 'rev-parse', '--abbrev-ref', 'HEAD' ] );
		if ( !branch.ok ) {
			return [ 'could not read the current git branch' ];
		}
		if ( branch.stdout === 'HEAD' ) {
			warnings.push( 'git is in detached HEAD state, not on the master branch' );
		} else if ( branch.stdout !== 'master' ) {
			warnings.push( `the current git branch is ${ branch.stdout }, not master` );
		}
		if ( !runGit( [ 'fetch', '--quiet' ] ).ok ) {
			warnings.push( 'could not fetch from the upstream, so the branch may be out of date' );
		}
		const counts = runGit( [ 'rev-list', '--left-right', '--count', 'HEAD...@{upstream}' ] );
		if ( !counts.ok ) {
			warnings.push( 'the current git branch has no upstream to compare with' );
			return warnings;
		}
		const [ ahead, behind ] = counts.stdout.split( /\s+/ ).map( Number );
		if ( ahead && behind ) {
			warnings.push( `the current git branch has diverged from its upstream (${ ahead } local and ${ behind } upstream commits differ)` );
		} else if ( behind ) {
			warnings.push( `the current git branch is ${ behind } commit(s) behind its upstream` );
		} else if ( ahead ) {
			warnings.push( `the current git branch is ${ ahead } commit(s) ahead of its upstream` );
		}
		return warnings;
	}

	// Asks a y/n question on the terminal and resolves true only for y or yes.
	confirm( question ) {
		if ( !process.stdin.isTTY ) {
			this.fail( `${ question.trim() } There is no terminal to answer on.` );
		}
		return new Promise( ( resolve ) => {
			const rl = readline.createInterface( { input: process.stdin, output: process.stdout } );
			rl.question( question, ( answer ) => {
				rl.close();
				resolve( /^y(es)?$/i.test( answer.trim() ) );
			} );
		} );
	}

	loadCredentials( file = this.credentialsPath ) {
		if ( !fs.existsSync( file ) ) {
			this.fail( 'scripts/credentials.txt not found. Copy scripts/credentials.example.txt to scripts/credentials.txt and fill it in.' );
		}
		const creds = {};
		for ( const rawLine of fs.readFileSync( file, 'utf8' ).split( /\r?\n/ ) ) {
			const line = rawLine.trim();
			if ( !line || line.startsWith( '#' ) ) {
				continue;
			}
			const eq = line.indexOf( '=' );
			if ( eq === -1 ) {
				continue;
			}
			creds[ line.slice( 0, eq ).trim() ] = line.slice( eq + 1 ).trim().replace( /^(["'])(.*)\1$/, '$2' );
		}
		for ( const key of [ 'TOOLFORGE_USERNAME', 'TOOLFORGE_SSH_KEY_PATH', 'TOOLFORGE_TOOL_NAME', 'TOOLFORGE_WEBSERVICE_TYPE', 'REDIS_PASSWORD' ] ) {
			if ( !creds[ key ] ) {
				this.fail( `${ key } is missing from scripts/credentials.txt.` );
			}
		}
		creds.TOOLFORGE_SSH_KEY_PATH = creds.TOOLFORGE_SSH_KEY_PATH.replace( /^~(?=[\\/])/, os.homedir() );
		if ( !fs.existsSync( creds.TOOLFORGE_SSH_KEY_PATH ) ) {
			this.fail( `SSH key not found: ${ creds.TOOLFORGE_SSH_KEY_PATH }` );
		}
		// These values end up in a remote shell command, so keep them strict.
		if ( !/^[a-z0-9][a-z0-9-]*$/.test( creds.TOOLFORGE_TOOL_NAME ) ) {
			this.fail( 'TOOLFORGE_TOOL_NAME must contain only lowercase letters, digits and hyphens.' );
		}
		if ( !/^python3\.[0-9]+$/.test( creds.TOOLFORGE_WEBSERVICE_TYPE ) ) {
			this.fail( 'TOOLFORGE_WEBSERVICE_TYPE must be a Python 3 image name, such as python3.13.' );
		}
		if ( /[\r\n\0]/.test( creds.REDIS_PASSWORD ) ) {
			this.fail( 'REDIS_PASSWORD must not contain newlines or NUL characters.' );
		}
		if ( !/^[a-zA-Z0-9][a-zA-Z0-9._-]*$/.test( creds.TOOLFORGE_USERNAME ) ) {
			this.fail( 'TOOLFORGE_USERNAME contains invalid characters.' );
		}
		return creds;
	}

	// Reads a line from the terminal without echoing it.
	promptHidden( question ) {
		return new Promise( ( resolve ) => {
			if ( !process.stdin.isTTY ) {
				this.fail( 'A passphrase is needed but there is no terminal to prompt on.' );
			}
			process.stdout.write( question );
			let input = '';
			process.stdin.setRawMode( true );
			process.stdin.resume();
			process.stdin.setEncoding( 'utf8' );
			const onData = ( chunk ) => {
				for ( const ch of chunk ) {
					if ( ch === '\r' || ch === '\n' || ch === '\u0004' ) {
						process.stdin.setRawMode( false );
						process.stdin.pause();
						process.stdin.removeListener( 'data', onData );
						process.stdout.write( '\n' );
						resolve( input );
						return;
					} else if ( ch === '\u0003' ) {
						process.stdout.write( '\n' );
						process.exit( 130 );
					} else if ( ch === '\u007f' || ch === '\b' ) {
						input = input.slice( 0, -1 );
					} else {
						input += ch;
					}
				}
			};
			process.stdin.on( 'data', onData );
		} );
	}

	// Creates a tiny executable that ssh uses (via SSH_ASKPASS) to obtain the passphrase non-interactively.
	// The passphrase itself is only passed through an environment variable, never written to disk.
	makeAskpass() {
		const dir = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-askpass-' ) );
		const isWindows = process.platform === 'win32';
		const file = path.join( dir, isWindows ? 'askpass.cmd' : 'askpass.sh' );
		const body = isWindows ?
			`@"${ process.execPath }" -p "process.env.REFILL_SSH_PASSPHRASE || ''"\r\n` :
			`#!/bin/sh\nexec "${ process.execPath }" -p 'process.env.REFILL_SSH_PASSPHRASE || ""'\n`;
		fs.writeFileSync( file, body, { mode: 0o700 } );
		return { file, cleanup: () => fs.rmSync( dir, { recursive: true, force: true } ) };
	}

	// Prompts for the key passphrase once and sets up the environment so every ssh call can read it via SSH_ASKPASS.
	async setupPassphrase() {
		const passphrase = await this.promptHidden( 'SSH key passphrase: ' );
		this.askpass = this.makeAskpass();
		this.sshEnv = {
			...process.env,
			REFILL_SSH_PASSPHRASE: passphrase,
			SSH_ASKPASS: this.askpass.file,
			SSH_ASKPASS_REQUIRE: 'force',
			// Older OpenSSH only uses SSH_ASKPASS when DISPLAY is set
			DISPLAY: process.env.DISPLAY || 'refill-deploy'
		};
	}

	// OpenSSH on Windows rejects keys with loose permissions, which is always the case for keys on a WSL (\\wsl.localhost\...)
	// or other network path. Copy such a key to a temp file readable only by the current user.
	secureKeyIfNeeded( creds ) {
		if ( process.platform !== 'win32' || !creds.TOOLFORGE_SSH_KEY_PATH.startsWith( '\\\\' ) ) {
			return;
		}
		this.keyCopyDir = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-key-' ) );
		const copy = path.join( this.keyCopyDir, 'key' );
		fs.copyFileSync( creds.TOOLFORGE_SSH_KEY_PATH, copy );
		const user = `${ process.env.USERDOMAIN }\\${ process.env.USERNAME }`;
		for ( const aclArgs of [ [ copy, '/inheritance:r' ], [ copy, '/grant:r', `${ user }:(R,D)` ] ] ) {
			const result = spawnSync( 'icacls', aclArgs, { stdio: 'ignore' } );
			if ( result.status !== 0 ) {
				this.fail( 'Could not restrict permissions on the temporary copy of the SSH key.' );
			}
		}
		creds.TOOLFORGE_SSH_KEY_PATH = copy;
	}

	remote( creds, remoteCommand, stdinSource, archiveSize, spawnProcess = spawn, log = console.log ) {
		return new Promise( ( resolve, reject ) => {
			// become expands shell variables before the script runs: $namespace was empty
			// during the namespace check. Decode the script only after becoming the tool.
			// Compress it because Git for Windows' ssh.exe truncates arguments longer than about 8,000 characters.
			const encodedCommand = zlib.deflateSync( remoteCommand ).toString( 'base64' );
			const launcher = `import base64,os,zlib;os.execvp("bash",["bash","-c",zlib.decompress(base64.b64decode("${ encodedCommand }")).decode()])`;
			const sshArgs = [
				'-i', creds.TOOLFORGE_SSH_KEY_PATH,
				'-o', 'IdentitiesOnly=yes',
				'-o', 'StrictHostKeyChecking=accept-new',
				`${ creds.TOOLFORGE_USERNAME }@login.toolforge.org`,
				`become ${ creds.TOOLFORGE_TOOL_NAME } python3 -c '${ launcher }'`
			];
			log( `> ssh ${ sshArgs.slice( 0, -1 ).join( ' ' ) } become ${ creds.TOOLFORGE_TOOL_NAME } [deployment script]` );
			const ssh = spawnProcess( 'ssh', sshArgs, { env: this.sshEnv, stdio: [ 'pipe', 'pipe', 'inherit' ] } );
			const heartbeat = setInterval( () => {
				log( 'Toolforge deployment is still in progress...' );
			}, 20000 );
			let bytesSent = 0;
			let lastReportedPercent = 0;
			let ready = false;
			let inputFinished = false;
			let streamError;
			const output = readline.createInterface( { input: ssh.stdout } );
			output.on( 'line', ( line ) => {
				if ( line !== 'REFILL_DEPLOY_ARCHIVE_READY' ) {
					log( line );
					return;
				}
				if ( ready ) {
					return;
				}
				ready = true;
				stdinSource.on( 'data', ( chunk ) => {
					bytesSent += chunk.length;
					const percent = archiveSize ? Math.floor( bytesSent * 100 / archiveSize ) : 100;
					if ( percent >= lastReportedPercent + 10 || bytesSent >= archiveSize ) {
						log( `Archive read for SSH (transfer not yet confirmed): ${ Math.min( percent, 100 ) }%` );
						lastReportedPercent = percent;
					}
				} );
				stdinSource.pipe( ssh.stdin );
			} );
			stdinSource.on( 'error', ( error ) => {
				streamError = error;
				stdinSource.unpipe( ssh.stdin );
				ssh.kill();
			} );
			ssh.stdin.on( 'error', ( error ) => {
				streamError = error;
				stdinSource.unpipe( ssh.stdin );
				stdinSource.destroy();
			} );
			ssh.stdin.on( 'finish', () => {
				inputFinished = true;
			} );
			ssh.stdin.write( creds.REDIS_PASSWORD + '\n' );
			ssh.on( 'error', ( error ) => {
				streamError = error;
				stdinSource.destroy();
			} );
			ssh.on( 'close', ( code, signal ) => {
				clearInterval( heartbeat );
				stdinSource.unpipe( ssh.stdin );
				stdinSource.destroy();
				const finish = () => {
					if ( code !== 0 ) {
						reject( new Error( `ssh ${ signal ? `terminated by ${ signal }` : `exited with code ${ code }` }${ streamError ? ` (${ streamError.message })` : '' }` ) );
					} else if ( streamError ) {
						reject( new Error( `Deployment upload failed: ${ streamError.message }` ) );
					} else if ( !ready || !inputFinished || bytesSent !== archiveSize ) {
						reject( new Error( 'Deployment archive was not completely sent to SSH.' ) );
					} else {
						resolve();
					}
				};
				if ( stdinSource.closed ) {
					finish();
				} else {
					stdinSource.once( 'close', finish );
				}
			} );
		} );
	}

	trackedFiles( directory ) {
		const result = spawnSync( 'git', [ 'ls-files', '--cached', '-z', '--', '.' ], { cwd: directory } );
		if ( result.error || result.status !== 0 ) {
			this.fail( `Could not list tracked files: ${ result.error ? result.error.message : result.stderr.toString().trim() }` );
		}
		return new Set( result.stdout.toString( 'utf8' ).split( '\0' ).filter( Boolean ) );
	}

	ignoredFiles( directory ) {
		const result = spawnSync( 'git', [ 'ls-files', '--others', '--ignored', '--exclude-standard', '--directory', '-z', '--', '.' ], { cwd: directory } );
		if ( result.error || result.status !== 0 ) {
			this.fail( `Could not list ignored files: ${ result.error ? result.error.message : result.stderr.toString().trim() }` );
		}
		return new Set( result.stdout.toString( 'utf8' ).split( '\0' ).filter( Boolean ).map( ( name ) => name.replace( /\/$/, '' ) ) );
	}

	archiveEntries( directory, tracked, ignored, reuploadVenv = false ) {
		const entries = [];
		const trackedDirectories = new Set();
		for ( const file of tracked ) {
			const parts = file.split( '/' );
			parts.pop();
			while ( parts.length ) {
				trackedDirectories.add( parts.join( '/' ) );
				parts.pop();
			}
		}
		const visit = ( relative, ignoredParent = false ) => {
			for ( const entry of fs.readdirSync( path.join( directory, relative ), { withFileTypes: true } ) ) {
				const name = relative ? `${ relative }/${ entry.name }` : entry.name;
				if ( name === 'scripts/credentials.txt' || ( !reuploadVenv && name === 'www/python/venv' ) ) {
					continue;
				}
				const root = name.split( '/' )[ 0 ];
				const protectedPath = this.protectedDirectories.includes( root ) || this.protectedFiles.includes( root );
				const trackedPath = tracked.has( name );
				const trackedDescendant = entry.isDirectory() && trackedDirectories.has( name );
				const venvPath = reuploadVenv && ( name === 'www/python/venv' || name.startsWith( 'www/python/venv/' ) );
				const venvAncestor = reuploadVenv && ( name === 'www' || name === 'www/python' );
				const ignoredPath = !venvPath && ( ignoredParent || ignored.has( name ) );
				if ( ignoredPath && !trackedPath && !trackedDescendant && !venvAncestor ) {
					continue;
				}
				if ( ( !protectedPath && !ignoredPath ) || trackedPath || venvAncestor ) {
					entries.push( name );
				}
				if ( entry.isDirectory() && ( ( !protectedPath && !ignoredPath ) || trackedDescendant || venvAncestor ) ) {
					visit( name, ignoredPath );
				}
			}
		};
		visit( '' );
		return entries;
	}

	createArchive( directory, archivePath, reuploadVenv = false ) {
		console.log( 'Listing tracked and ignored files...' );
		const tracked = this.trackedFiles( directory );
		const ignored = this.ignoredFiles( directory );
		console.log( 'Collecting deployment files...' );
		const entries = this.archiveEntries( directory, tracked, ignored, reuploadVenv );
		console.log( `Creating deployment archive (${ entries.length } entries)...` );
		const input = Buffer.from( entries.map( ( entry ) => `${ entry }\0` ).join( '' ), 'utf8' );
		const result = spawnSync( 'tar', [ '-C', directory, '-cf', archivePath, '--no-recursion', '--null', '-T', '-' ], {
			input,
			stdio: [ 'pipe', 'inherit', 'inherit' ]
		} );
		if ( result.error || result.status !== 0 ) {
			this.fail( `Could not create deployment archive${ result.error ? `: ${ result.error.message }` : '.' }` );
		}
	}

	deploymentCommand( replaceExisting = true, reuploadVenv = false ) {
		const protectedPaths = [ ...this.protectedDirectories, ...this.protectedFiles ].map( ( name ) => `-path "./${ name }"` ).join( ' -o ' );
		return [
			'cd ~',
			'[ "$PWD" != / ]',
			...( replaceExisting ? [
				'echo "Removing existing unprotected files..."',
				`find . -mindepth 1 \\( -path "./www" -o -path "./www/python" \\) -o \\( ${ protectedPaths } -o -path "./www/python/venv" \\) -prune -o -exec rm -rf -- {} + -prune`
			] : [] ),
			...( reuploadVenv ? [
				'echo "Removing the existing virtual environment..."',
				'rm -rf -- www/python/venv'
			] : [] ),
			'echo "Extracting deployment archive..."',
			'tar -xf -',
			// Windows tar loses executable permissions; restore them for virtualenv commands after upload.
			...( reuploadVenv ? [
				'echo "Restoring virtual environment executable permissions..."',
				'if [ -d www/python/venv/bin ]; then find www/python/venv/bin -maxdepth 1 -type f ! -name "activate*" -exec chmod a+x -- {} +; fi'
			] : [] ),
			'echo "Remote file deployment complete."'
		].join( ' && ' );
	}

	checkRestartInfrastructure( toolName ) {
		return [
			'jobs=$(toolforge jobs list)',
			`legacy=$(kube get deployment ${ toolName }-worker ${ toolName }-scheduler --ignore-not-found -o name)`,
			'if [ -n "$legacy" ]; then echo "Legacy deployments require a separate migration; refusing to replace files:" >&2; printf "%s\\n" "$legacy" >&2; exit 1; fi',
			`managedweb=$(kube get deployments -l app.kubernetes.io/managed-by=webservice,name=${ toolName } --field-selector=metadata.name=${ toolName } -o name)`,
			'if [ -z "$managedweb" ]; then echo "Managed webservice not found; refusing to replace files. Use --rebuild-redis-and-workers to set up managed infrastructure." >&2; exit 1; fi',
			`worker=$(kube get deployments -l "app.kubernetes.io/created-by=${ toolName },app.kubernetes.io/managed-by=toolforge-jobs-framework,app.kubernetes.io/name=refill-worker" --field-selector=metadata.name=refill-worker -o name)`,
			'if [ -z "$worker" ] || ! printf "%s\\n" "$jobs" | grep -Eq "[|][[:space:]]*refill-worker[[:space:]]*[|]"; then echo "Managed refill-worker job not found; refusing to replace files. Use --rebuild-redis-and-workers to set up managed infrastructure." >&2; exit 1; fi',
			`redis=$(kube get deployments -l "app.kubernetes.io/created-by=${ toolName },app.kubernetes.io/managed-by=toolforge-jobs-framework,app.kubernetes.io/name=redis" --field-selector=metadata.name=redis -o name)`,
			'if [ -z "$redis" ] || ! printf "%s\\n" "$jobs" | grep -Eq "[|][[:space:]]*redis[[:space:]]*[|]"; then echo "Managed Redis job not found; refusing to replace files." >&2; exit 1; fi',
			// The Redis image is built with buildpacks, so redis-cli is only on the PATH when run through the buildpack launcher.
			`{ redis_ping=; { kube rollout status deployment/redis --timeout=120s && redis_ping=$(kube exec deployment/redis --request-timeout=15s -- /cnb/lifecycle/launcher -- sh -c 'if [ -z "$REDIS_PASSWORD" ]; then echo "REDIS_PASSWORD is not set in the Redis pod."; exit 1; fi; REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli -h redis --raw ping' 2>&1) && [ "$(printf "%s\\n" "$redis_ping" | tail -n 1)" = PONG ]; } || { echo "Redis did not pass its rollout or authenticated ping; refusing to replace files." >&2; if [ -n "$redis_ping" ]; then printf "%s\\n" "$redis_ping" >&2; fi; exit 1; }; }`
		].join( ' && ' );
	}

	removeManagedInfrastructure( toolName, webserviceType ) {
		return [
			'echo "Listing tool-owned deployments and jobs before removal..."',
			'kube get deployments -o wide --show-labels',
			'jobs=$(toolforge jobs list)',
			'printf "%s\\n" "$jobs"',
			'envvars=$(toolforge envvars list)',
			'job_exists() { printf "%s\\n" "$jobs" | grep -Eq "[|][[:space:]]*$1[[:space:]]*[|]"; }',
			'wait_for_pods() { pods=$(kube get pods -l "$1" -o name) || return; if [ -n "$pods" ]; then kube wait --for=delete $pods --timeout=120s; fi; }',
			'wait_for_deployment() { resource=$(kube get deployment "$1" --ignore-not-found -o name) || return; if [ -n "$resource" ]; then kube wait --for=delete "$resource" --timeout=120s; fi; }',
			`legacy=$(kube get deployment ${ toolName }-worker ${ toolName }-scheduler --ignore-not-found -o name)`,
			'if [ -n "$legacy" ]; then echo "Legacy deployments require a separate migration; refusing to replace files:" >&2; printf "%s\\n" "$legacy" >&2; exit 1; fi',
			`webdeployment=$(kube get deployment ${ toolName } --ignore-not-found -o name)`,
			`managedweb=$(kube get deployments -l app.kubernetes.io/managed-by=webservice,name=${ toolName } --field-selector=metadata.name=${ toolName } -o name)`,
			'if [ -n "$webdeployment" ] && [ -z "$managedweb" ]; then echo "The web deployment is not managed by webservice; refusing to remove it." >&2; exit 1; fi',
			`check_job() { existing=$(kube get deployment "$1" --ignore-not-found -o name) || return; owned=$(kube get deployments -l "app.kubernetes.io/created-by=${ toolName },app.kubernetes.io/managed-by=toolforge-jobs-framework,app.kubernetes.io/name=$1" --field-selector="metadata.name=$1" -o name) || return; if [ -n "$existing" ] && { [ -z "$owned" ] || ! job_exists "$1"; }; then echo "Job deployment $1 is not an identified Toolforge job for this tool; refusing to remove it." >&2; return 1; fi; }`,
			'check_job refill-worker',
			'check_job redis',
			'echo "Stopping ReFill webservice and jobs..."',
			`if [ -n "$managedweb" ]; then webservice ${ webserviceType } stop; fi`,
			'if job_exists refill-worker; then toolforge jobs delete refill-worker; fi',
			'if job_exists redis; then toolforge jobs delete redis; fi',
			`wait_for_deployment ${ toolName }`,
			'wait_for_deployment refill-worker',
			'wait_for_deployment redis',
			`wait_for_pods app.kubernetes.io/managed-by=webservice,name=${ toolName }`,
			`wait_for_pods app.kubernetes.io/name=refill-worker,app.kubernetes.io/managed-by=toolforge-jobs-framework,app.kubernetes.io/created-by=${ toolName }`,
			`wait_for_pods app.kubernetes.io/name=redis,app.kubernetes.io/managed-by=toolforge-jobs-framework,app.kubernetes.io/created-by=${ toolName }`,
			'echo "Removing ReFill environment settings..."',
			'if printf "%s\\n" "$envvars" | grep -Eq "^[[:space:]]*REDIS_PASSWORD[[:space:]]"; then toolforge envvars delete --yes-im-sure REDIS_PASSWORD > /dev/null; fi',
			'if printf "%s\\n" "$envvars" | grep -Eq "^[[:space:]]*CELERY_CONFIG_MODULE[[:space:]]"; then toolforge envvars delete --yes-im-sure CELERY_CONFIG_MODULE > /dev/null; fi',
			'if printf "%s\\n" "$envvars" | grep -Eq "^[[:space:]]*REFILL_TOOL_NAME[[:space:]]"; then toolforge envvars delete --yes-im-sure REFILL_TOOL_NAME > /dev/null; fi',
			'unset envvars'
		].join( ' && ' );
	}

	webserviceRolloutCommand( toolName ) {
		const waitForRollout = `kube rollout status deployment/${ toolName } --timeout=120s`;
		const podSelector = `app.kubernetes.io/managed-by=webservice,name=${ toolName }`;
		return [
			`unready_web_pods() { kube get pods -l ${ podSelector } -o 'jsonpath={range .items[*]}{.metadata.name} {.status.containerStatuses[0].ready}{"\\n"}{end}' | awk '$2 != "true" { print $1 }'; }`,
			`show_web_diagnostics() { kube get pods -l ${ podSelector } -o wide; for pod in $(unready_web_pods); do echo "--- $pod: container state ---"; kube describe pod "$pod" | sed -n "/State:/,/Restart Count:/p"; echo "--- $pod: events ---"; kube get events --field-selector "involvedObject.name=$pod" --sort-by=.lastTimestamp; echo "--- $pod: logs (last 100 lines) ---"; kube logs "$pod" --previous --tail=100 || kube logs "$pod" --tail=100; done; }`,
			'replace_unready_web_pods() { pods=$(unready_web_pods) && [ -n "$pods" ] && echo "Deleting the failed webservice pod and trying once more..." && kube delete pod $pods --wait=false; }',
			`{ ${ waitForRollout } || { echo "The webservice did not start. Diagnostics:" >&2; show_web_diagnostics >&2; replace_unready_web_pods && ${ waitForRollout }; } || { echo "The webservice still did not start. Diagnostics:" >&2; show_web_diagnostics >&2; echo "The files were uploaded and the worker was restarted. Only the webservice restart failed." >&2; exit 1; }; }`
		].join( ' && ' );
	}

	publicApiReadinessCommand( toolName ) {
		return `{ attempt=1; while :; do status=$(curl -fs -o /dev/null -w "%{http_code}" --connect-timeout 5 --max-time 10 https://${ toolName }.toolforge.org/); ` +
			'curl_status=$?; if [ "$curl_status" -eq 0 ] && [ "$status" = 200 ]; then echo "Success: the public API is responding (HTTP 200)."; break; fi; ' +
			'if [ "$attempt" -ge 20 ]; then printf "Public API did not become ready after %s attempts (last HTTP status: %s; curl exit: %s).\\n" "$attempt" "${status:-unavailable}" "$curl_status" >&2; exit 1; fi; ' +
			'printf "Public API is still starting, which is normal after a restart (HTTP %s; curl exit %s); checking again (%s/20)...\\n" "${status:-unavailable}" "$curl_status" "$attempt"; sleep 3; attempt=$((attempt + 1)); done; }';
	}

	workerReadinessCommand( toolName ) {
		const projectPath = `/data/project/${ toolName }`;
		return `{ attempt=0; until kube exec deployment/refill-worker -- ${ projectPath }/www/python/venv/bin/python -m celery --workdir ${ projectPath }/www/python/src --config celeryconfig_toolforge -A refill.tasks inspect --timeout=5 ping > /dev/null 2>&1; do attempt=$((attempt + 1)); if [ "$attempt" -ge 6 ]; then echo "Celery did not respond; inspect the refill-worker logs and Redis connection." >&2; kube get pods >&2; echo "--- ${ projectPath }/refill-worker.err (last 40 lines) ---" >&2; tail -n 40 ${ projectPath }/refill-worker.err >&2; echo "--- ${ projectPath }/refill-worker.out (last 15 lines) ---" >&2; tail -n 15 ${ projectPath }/refill-worker.out >&2; exit 1; fi; sleep 5; done; }`;
	}

	rebuildToolforge( toolName, webserviceType ) {
		const projectPath = `/data/project/${ toolName }`;
		return [
			'echo "Creating Redis and Celery settings..."',
			'printf "%s" "$redis_password" | toolforge envvars create REDIS_PASSWORD > /dev/null',
			'unset redis_password',
			'toolforge envvars create CELERY_CONFIG_MODULE celeryconfig_toolforge > /dev/null',
			`toolforge envvars create REFILL_TOOL_NAME ${ toolName } > /dev/null`,
			'toolforge jobs run --image tool-containers/redis:latest --command server --continuous --emails none --port 6379 redis',
			'kube rollout status deployment/redis --timeout=120s',
			`toolforge jobs run --image ${ webserviceType } --command "${ projectPath }/www/python/venv/bin/python -m celery --workdir ${ projectPath }/www/python/src --config celeryconfig_toolforge -A refill.tasks worker -Q refill-${ toolName } --concurrency=4 --loglevel=INFO" --mem 2Gi --health-check-script "find /tmp/refill-worker-heartbeat -mmin -2 | grep -q ." --continuous --emails none refill-worker`,
			'kube rollout status deployment/refill-worker --timeout=120s',
			'echo "Waiting for the Celery worker to respond through Redis..."',
			this.workerReadinessCommand( toolName ),
			`webservice ${ webserviceType } start`,
			this.webserviceRolloutCommand( toolName ),
			'echo "Checking the public API..."',
			this.publicApiReadinessCommand( toolName ),
			'echo "ReFill infrastructure recreated."'
		].join( ' && ' );
	}

	restartToolforge( toolName ) {
		return [
			'unset redis_password',
			'echo "Restarting the ReFill worker..."',
			'kube rollout restart deployment/refill-worker',
			'kube rollout status deployment/refill-worker --timeout=120s',
			'echo "Waiting for the Celery worker to respond through Redis..."',
			this.workerReadinessCommand( toolName ),
			'echo "Restarting the ReFill webservice..."',
			`kube rollout restart deployment/${ toolName }`,
			this.webserviceRolloutCommand( toolName ),
			'echo "Checking the public API..."',
			this.publicApiReadinessCommand( toolName )
		].join( ' && ' );
	}

	toolforgeDeploymentCommand( toolName, webserviceType, rebuildRedisAndWorkers = false, reuploadVenv = false, projectHome = '/data/project' ) {
		return [
			'set -o pipefail',
			'IFS= read -r redis_password',
			`{ [ "$(id -un)" = "tools.${ toolName }" ] || { echo "Wrong Toolforge account; refusing deployment." >&2; exit 1; }; }`,
			`{ [ "$HOME" = "${ projectHome }/${ toolName }" ] || { echo "Wrong tool home; refusing deployment." >&2; exit 1; }; }`,
			'{ if [ -L "$HOME/www" ] || [ -L "$HOME/www/python" ]; then echo "Tool home www and www/python must not be symlinks; refusing deployment." >&2; exit 1; fi; }',
			...( reuploadVenv ? [] : [
				'{ if [ ! -f "$HOME/www/python/venv/bin/python" ] || [ ! -f "$HOME/www/python/venv/bin/celery" ]; then echo "Remote virtual environment is missing Python or Celery; deploy with --reupload-venv." >&2; exit 1; fi; }'
			] ),
			'namespace=$(kubectl config view --minify -o "jsonpath={.contexts[0].context.namespace}")',
			`{ [ "$namespace" = "tool-${ toolName }" ] || { printf "Wrong Kubernetes namespace: expected tool-${ toolName }, got [%s] on %s; refusing deployment.\\n" "$namespace" "$(hostname)" >&2; exit 1; }; }`,
			`kube() { kubectl --namespace=tool-${ toolName } "$@"; }`,
			`( ${ rebuildRedisAndWorkers ? this.removeManagedInfrastructure( toolName, webserviceType ) : this.checkRestartInfrastructure( toolName ) } ) < /dev/null`,
			'echo "REFILL_DEPLOY_ARCHIVE_READY"',
			this.deploymentCommand( rebuildRedisAndWorkers, reuploadVenv ),
			rebuildRedisAndWorkers ? this.rebuildToolforge( toolName, webserviceType ) : this.restartToolforge( toolName )
		].join( ' && ' );
	}

	runDocker( dockerArgs, toolName, webserviceType ) {
		console.log( `> docker ${ dockerArgs.join( ' ' ) }` );
		const result = spawnSync( 'docker', dockerArgs, {
			cwd: this.apiDir,
			stdio: 'inherit',
			env: {
				...process.env,
				TOOLFORGE_TOOL_NAME: toolName,
				TOOLFORGE_PYTHON_IMAGE: `docker-registry.tools.wmflabs.org/toolforge-${ webserviceType.replace( '.', '' ) }-sssd-web:latest`
			}
		} );
		if ( result.error || result.status !== 0 ) {
			const detail = result.error ? result.error.message : `exit code ${ result.status }`;
			this.fail( `Docker command failed: docker ${ dockerArgs.join( ' ' ) } (${ detail }).` );
		}
	}

	buildPythonDependencies( toolName, webserviceType, pythonDir = path.join( this.apiDir, 'www', 'python' ), runDockerCommand = this.runDocker.bind( this ) ) {
		const venvPath = path.join( pythonDir, 'venv' );
		const backupPath = path.join( pythonDir, `.venv-backup-${ process.pid }` );
		const projectPath = `/data/project/${ toolName }`;
		let backedUpVenv = false;

		if ( fs.existsSync( backupPath ) ) {
			this.fail( `Temporary virtual environment backup already exists: ${ backupPath }` );
		}
		if ( fs.existsSync( venvPath ) ) {
			fs.renameSync( venvPath, backupPath );
			backedUpVenv = true;
		}

		try {
			runDockerCommand( [ 'compose', 'build', 'refill-api' ], toolName, webserviceType );
			console.log( `Building the ${ webserviceType } environment for Toolforge tool "${ toolName }"...` );
			runDockerCommand( [
				'compose', 'run', '--rm', 'refill-api', 'bash', '-c',
				`set -eu; venv=${ projectPath }/www/python/venv; ` +
				'if [ -e "$venv" ]; then echo "Remove or move the existing www/python/venv before rebuilding." >&2; exit 1; fi; ' +
				`${ webserviceType } -m venv --copies "$venv"; if [ -L "$venv/lib64" ]; then rm "$venv/lib64"; fi; ` +
				`"$venv/bin/python" -m pip install -r ${ projectPath }/www/python/src/requirements.txt; ` +
				'"$venv/bin/python" -m pip check; "$venv/bin/celery" --version'
			], toolName, webserviceType );
		} catch ( error ) {
			try {
				fs.rmSync( venvPath, { recursive: true, force: true } );
				if ( backedUpVenv ) {
					fs.renameSync( backupPath, venvPath );
				}
			} catch ( restoreError ) {
				throw new Error( `${ error.message }; failed to restore the previous virtual environment: ${ restoreError.message }`, { cause: error } );
			}
			throw error;
		}

		if ( backedUpVenv ) {
			fs.rmSync( backupPath, { recursive: true, force: true } );
		}
	}

	preparePythonDependencies( creds, pipInstall, pythonDir = path.join( this.apiDir, 'www', 'python' ), build = this.buildPythonDependencies.bind( this ) ) {
		if ( pipInstall ) {
			build( creds.TOOLFORGE_TOOL_NAME, creds.TOOLFORGE_WEBSERVICE_TYPE, pythonDir );
			return;
		}
		const bin = path.join( pythonDir, 'venv', 'bin' );
		for ( const file of [ 'python', 'celery' ] ) {
			if ( !fs.existsSync( path.join( bin, file ) ) ) {
				this.fail( `Local virtual environment is missing ${ file }. Run deployment with --pip-install to rebuild it.` );
			}
		}
		// A venv older than requirements.txt would upload stale packages (e.g. a kombu that the Toolforge Redis can't run).
		const requirements = path.join( pythonDir, 'src', 'requirements.txt' );
		if ( fs.existsSync( requirements ) &&
			fs.statSync( requirements ).mtimeMs > fs.statSync( path.join( bin, 'python' ) ).mtimeMs ) {
			this.fail( 'requirements.txt is newer than the local virtual environment. Run deployment with --pip-install to rebuild it.' );
		}
		console.log( 'Using the existing local Python environment; skipping Docker.' );
	}
}

if ( require.main === module ) {
	const deploy = new Deploy();
	deploy.execute().catch( ( e ) => {
		console.error( `Error: ${ e.message }` );
		process.exitCode = 1;
	} );
}

module.exports = Deploy;
