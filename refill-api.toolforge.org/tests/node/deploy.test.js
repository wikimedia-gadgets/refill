'use strict';

const assert = require( 'node:assert/strict' );
const fs = require( 'node:fs' );
const os = require( 'node:os' );
const path = require( 'node:path' );
const zlib = require( 'node:zlib' );
const { spawn, spawnSync } = require( 'node:child_process' );
const { Readable } = require( 'node:stream' );
const { test } = require( 'node:test' );
const Deploy = require( '../../scripts/deploy.js' );
const deploy = new Deploy();

function run( command, args, options = {} ) {
	const result = spawnSync( command, args, { encoding: 'utf8', ...options } );
	assert.equal( result.status, 0, `${ command } failed: ${ result.error || result.stderr }` );
	return result.stdout;
}

function write( root, name, content ) {
	const file = path.join( root, name );
	fs.mkdirSync( path.dirname( file ), { recursive: true } );
	fs.writeFileSync( file, content );
}

test( 'rejects removed and unknown options before deployment', () => {
	for ( const args of [ [ '--dry-run' ], [ '--pip-install', '--dry-run' ], [ '--unknown' ] ] ) {
		const result = spawnSync( process.execPath, [ path.join( __dirname, '../../scripts/deploy.js' ), ...args ], { encoding: 'utf8' } );
		assert.equal( result.status, 1 );
		assert.match( result.stderr, /Error: Unknown option: --(dry-run|unknown)/ );
		assert.equal( result.stdout, '' );
	}
} );

function fakeGit( outputs ) {
	return ( args ) => outputs[ args[ 0 ] ] || { ok: true, stdout: '' };
}

test( 'gitWarnings reports branch and upstream problems', () => {
	for ( const [ outputs, expected ] of [
		[ { 'rev-parse': { ok: true, stdout: 'master' }, 'rev-list': { ok: true, stdout: '0\t0' } }, [] ],
		[ { 'rev-parse': { ok: true, stdout: 'feature' }, 'rev-list': { ok: true, stdout: '0\t3' } }, [
			'the current git branch is feature, not master',
			'the current git branch is 3 commit(s) behind its upstream'
		] ],
		[ { 'rev-parse': { ok: true, stdout: 'HEAD' }, 'rev-list': { ok: false, stdout: '' } }, [
			'git is in detached HEAD state, not on the master branch',
			'the current git branch has no upstream to compare with'
		] ],
		[ { 'rev-parse': { ok: true, stdout: 'master' }, fetch: { ok: false, stdout: '' }, 'rev-list': { ok: true, stdout: '2\t1' } }, [
			'could not fetch from the upstream, so the branch may be out of date',
			'the current git branch has diverged from its upstream (2 local and 1 upstream commits differ)'
		] ],
		[ { 'rev-parse': { ok: true, stdout: 'master' }, 'rev-list': { ok: true, stdout: '4\t0' } }, [
			'the current git branch is 4 commit(s) ahead of its upstream'
		] ]
	] ) {
		assert.deepEqual( deploy.gitWarnings( fakeGit( outputs ) ), expected );
	}
} );

test( 'checkGitState asks about each warning and continues when confirmed', async () => {
	const questions = [];
	await deploy.checkGitState( fakeGit( {
		'rev-parse': { ok: true, stdout: 'feature' },
		'rev-list': { ok: true, stdout: '0\t1' }
	} ), async ( question ) => {
		questions.push( question );
		return true;
	} );
	assert.deepEqual( questions, [
		'Warning: the current git branch is feature, not master. Continue? y/n ',
		'Warning: the current git branch is 1 commit(s) behind its upstream. Continue? y/n '
	] );
} );

test( 'checkGitState cancels the deployment when a warning is declined', async () => {
	let asked = 0;
	await assert.rejects( deploy.checkGitState( fakeGit( {
		'rev-parse': { ok: true, stdout: 'feature' },
		'rev-list': { ok: true, stdout: '0\t0' }
	} ), async () => {
		asked++;
		return false;
	} ), /Deployment cancelled\./ );
	assert.equal( asked, 1 );
} );

test( 'execute checks git state before loading credentials', async () => {
	const instance = new Deploy();
	instance.checkGitState = async () => { throw new Error( 'Deployment cancelled.' ); };
	instance.loadCredentials = () => { throw new Error( 'Unexpected credentials load' ); };
	await assert.rejects( instance.execute(), /Deployment cancelled\./ );
} );

test( 'execute selects dependency preparation from --pip-install', async () => {
	for ( const [ args, expected ] of [
		[ [], [] ],
		[ [ '--pip-install' ], [ true ] ],
		[ [ '--reupload-venv' ], [ false ] ],
		[ [ '--pip-install', '--reupload-venv' ], [ true ] ]
	] ) {
		const previousArgv = process.argv;
		let instance;
		try {
			process.argv = [ process.execPath, 'deploy.js', ...args ];
			instance = new Deploy();
		} finally {
			process.argv = previousArgv;
		}
		const creds = { TOOLFORGE_TOOL_NAME: 'example', TOOLFORGE_WEBSERVICE_TYPE: 'python3.13' };
		const calls = [];
		instance.checkGitState = async () => {};
		instance.loadCredentials = () => creds;
		instance.setupPassphrase = async () => {};
		instance.secureKeyIfNeeded = () => {};
		instance.preparePythonDependencies = ( actual, pipInstall ) => calls.push( [ actual, pipInstall ] );
		instance.createArchive = () => { throw new Error( 'stop after dependency preparation' ); };

		await assert.rejects( instance.execute(), /stop after dependency preparation/ );
		assert.deepEqual( calls, expected.map( ( pipInstall ) => [ creds, pipInstall ] ) );
	}
} );

test( 'rebuild and reupload options are passed to archive and remote command', async () => {
	const previousArgv = process.argv;
	let instance;
	try {
		process.argv = [ process.execPath, 'deploy.js', '--rebuild-redis-and-workers', '--reupload-venv' ];
		instance = new Deploy();
	} finally {
		process.argv = previousArgv;
	}
	instance.checkGitState = async () => {};
	instance.loadCredentials = () => ( { TOOLFORGE_TOOL_NAME: 'example', TOOLFORGE_WEBSERVICE_TYPE: 'python3.13' } );
	instance.setupPassphrase = async () => {};
	instance.secureKeyIfNeeded = () => {};
	instance.preparePythonDependencies = () => {};
	instance.createArchive = ( directory, file, reupload ) => {
		assert.equal( reupload, true );
		fs.writeFileSync( file, 'archive' );
	};
	instance.toolforgeDeploymentCommand = ( name, type, rebuild, reupload ) => {
		assert.equal( name, 'example' );
		assert.equal( type, 'python3.13' );
		assert.equal( rebuild, true );
		assert.equal( reupload, true );
		throw new Error( 'stop before remote connection' );
	};

	await assert.rejects( instance.execute(), /stop before remote connection/ );
} );

test( 'execute uploads the archive without requiring or running Selenium', async ( t ) => {
	const instance = new Deploy();
	instance.seleniumRunner = path.join( __filename, 'missing' );
	const previousExitCode = process.exitCode;
	t.after( () => { process.exitCode = previousExitCode; } );
	process.exitCode = 0;
	let cleaned = false;
	instance.checkGitState = async () => {};
	instance.loadCredentials = () => ( { TOOLFORGE_TOOL_NAME: 'example', TOOLFORGE_WEBSERVICE_TYPE: 'python3.13' } );
	instance.setupPassphrase = async () => { instance.askpass = { cleanup: () => { cleaned = true; } }; };
	instance.secureKeyIfNeeded = () => {};
	instance.preparePythonDependencies = () => {};
	instance.createArchive = ( directory, file, reupload ) => {
		assert.equal( reupload, false );
		fs.writeFileSync( file, 'archive' );
	};
	instance.toolforgeDeploymentCommand = ( name, type, rebuild, reupload ) => {
		assert.equal( reupload, false );
		return 'command';
	};
	instance.remote = async ( creds, command, stream, size ) => {
		assert.equal( command, 'command' );
		assert.equal( size, 7 );
		let content = '';
		for await ( const chunk of stream ) {
			content += chunk;
		}
		assert.equal( content, 'archive' );
	};
	instance.runBackendSeleniumTests = () => { throw new Error( 'Unexpected Selenium test run' ); };

	await instance.execute();

	assert.equal( process.exitCode, 0 );
	assert.equal( cleaned, true );
} );

test( 'execute cleans up after a remote failure', async () => {
	const instance = new Deploy();
	instance.pipInstall = true;
	const calls = [];
	const creds = { TOOLFORGE_TOOL_NAME: 'example', TOOLFORGE_WEBSERVICE_TYPE: 'python3.13' };
	let archivePath;
	instance.checkGitState = async () => {};
	instance.loadCredentials = () => creds;
	instance.setupPassphrase = async () => {
		calls.push( 'passphrase' );
		instance.askpass = { cleanup: () => calls.push( 'cleanup' ) };
	};
	instance.secureKeyIfNeeded = ( actual ) => {
		assert.equal( actual, creds );
		calls.push( 'secure key' );
	};
	instance.preparePythonDependencies = ( actual, pipInstall ) => {
		assert.equal( actual, creds );
		assert.equal( pipInstall, true );
		calls.push( 'dependencies' );
	};
	instance.createArchive = ( directory, file ) => {
		assert.equal( directory, instance.apiDir );
		archivePath = file;
		fs.writeFileSync( file, 'archive' );
		calls.push( 'archive' );
	};
	instance.toolforgeDeploymentCommand = () => 'command';
	instance.remote = async ( actual, command, stream, size ) => {
		assert.equal( actual, creds );
		assert.equal( command, 'command' );
		assert.equal( size, 7 );
		await new Promise( ( resolve, reject ) => {
			stream.on( 'error', reject );
			stream.on( 'close', resolve );
			stream.destroy();
		} );
		calls.push( 'remote' );
		throw new Error( 'connection failed' );
	};

	await assert.rejects( instance.execute(), /connection failed/ );
	assert.deepEqual( calls, [ 'passphrase', 'secure key', 'dependencies', 'archive', 'remote', 'cleanup' ] );
	assert.equal( fs.existsSync( path.dirname( archivePath ) ), false );
} );

test( 'default dependency builder and Docker callback retain their instance', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-deploy-instance-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const instance = new Deploy();
	const calls = [];
	instance.runDocker = function ( args ) {
		assert.equal( this, instance );
		calls.push( args.slice( 0, 2 ) );
	};

	instance.preparePythonDependencies( { TOOLFORGE_TOOL_NAME: 'example', TOOLFORGE_WEBSERVICE_TYPE: 'python3.13' }, true, temp );

	assert.deepEqual( calls, [ [ 'compose', 'build' ], [ 'compose', 'run' ] ] );
} );

test( 'passphrase setup provides an SSH helper that reads the environment', async () => {
	const instance = new Deploy();
	const passphrase = `test '$ & % "!` + '\\';
	instance.promptHidden = async () => passphrase;
	await instance.setupPassphrase();
	try {
		assert.equal( instance.sshEnv.SSH_ASKPASS, instance.askpass.file );
		assert.equal( instance.sshEnv.SSH_ASKPASS_REQUIRE, 'force' );
		assert.equal( fs.readFileSync( instance.askpass.file, 'utf8' ).includes( passphrase ), false );
		for ( const value of [ passphrase, '' ] ) {
			const result = spawnSync( `"${ instance.askpass.file }"`, {
				shell: true,
				env: { ...instance.sshEnv, REFILL_SSH_PASSPHRASE: value },
				encoding: 'utf8'
			} );
			assert.equal( result.status, 0, String( result.error || result.stderr ) );
			assert.equal( result.stdout, value + '\n' );
			assert.equal( result.stderr, '' );
		}
	} finally {
		instance.askpass.cleanup();
	}
	assert.equal( fs.existsSync( instance.askpass.file ), false );
} );

test( 'does not read or report archive progress when remote checks fail', async () => {
	let reads = 0;
	const source = new Readable( {
		read() {
			reads++;
			this.push( Buffer.from( 'archive' ) );
			this.push( null );
		}
	} );
	const output = [];
	const creds = { TOOLFORGE_SSH_KEY_PATH: 'key', TOOLFORGE_USERNAME: 'user', TOOLFORGE_TOOL_NAME: 'tool', REDIS_PASSWORD: 'secret' };
	await assert.rejects( deploy.remote( creds, 'command', source, 7, () => spawn( process.execPath, [
		'-e', 'process.stdin.once("data", () => process.exit(23));'
	], { stdio: [ 'pipe', 'pipe', 'ignore' ] } ), ( line ) => output.push( line ) ), /ssh exited with code 23/ );
	assert.equal( reads, 0 );
	assert.equal( source.destroyed, true );
	assert.equal( output.some( ( line ) => line.includes( 'Archive read' ) ), false );
} );

test( 'streams the archive only after remote readiness and confirms SSH success', async () => {
	const output = [];
	const creds = { TOOLFORGE_SSH_KEY_PATH: 'key', TOOLFORGE_USERNAME: 'user', TOOLFORGE_TOOL_NAME: 'tool', REDIS_PASSWORD: 'secret' };
	const command = 'probe=hello; printf "%s" "$probe"';
	const mockSsh = [
		'let data = ""; let ready = false;',
		'process.stdin.on("data", chunk => { data += chunk; if (!ready && data.includes("\\n")) { ready = true; console.log("REFILL_DEPLOY_ARCHIVE_READY"); } });',
		'process.stdin.on("end", () => { if (data !== "secret\\narchive") process.exitCode = 2; else console.log("remote complete"); });'
	].join( '' );
	await deploy.remote( creds, command, Readable.from( [ Buffer.from( 'archive' ) ] ), 7, ( executable, args ) => {
		assert.equal( executable, 'ssh' );
		const launcher = args[ args.length - 1 ];
		assert.match( launcher, /^become tool python3 -c '/ );
		assert.doesNotMatch( launcher, /\$/ );
		const encoded = launcher.match( /b64decode\("([A-Za-z0-9+/=]+)"\)/ )[ 1 ];
		assert.equal( zlib.inflateSync( Buffer.from( encoded, 'base64' ) ).toString( 'utf8' ), command );
		return spawn( process.execPath, [ '-e', mockSsh ], { stdio: [ 'pipe', 'pipe', 'ignore' ] } );
	}, ( line ) => output.push( line ) );
	assert.ok( output.some( ( line ) => line.includes( 'Archive read for SSH' ) ) );
	assert.ok( output.includes( 'remote complete' ) );
	assert.equal( output.some( ( line ) => line.includes( 'REFILL_DEPLOY_ARCHIVE_READY' ) || line.includes( 'secret' ) ), false );
} );

test( 'stops reading and fails when SSH exits during upload', async () => {
	const source = new Readable( {
		read() {
			this.push( Buffer.alloc( 65536 ) );
		}
	} );
	const output = [];
	const creds = { TOOLFORGE_SSH_KEY_PATH: 'key', TOOLFORGE_USERNAME: 'user', TOOLFORGE_TOOL_NAME: 'tool', REDIS_PASSWORD: 'secret' };
	const mockSsh = [
		'let ready = false;',
		'process.stdin.on("data", () => { if (!ready) { ready = true; console.log("REFILL_DEPLOY_ARCHIVE_READY"); } else process.exit(23); });'
	].join( '' );
	await assert.rejects( deploy.remote( creds, 'command', source, 1024 * 1024 * 1024, () => spawn(
		process.execPath, [ '-e', mockSsh ], { stdio: [ 'pipe', 'pipe', 'ignore' ] }
	), ( line ) => output.push( line ) ), /ssh exited with code 23/ );
	assert.equal( source.destroyed, true );
	const count = output.length;
	await new Promise( ( resolve ) => setTimeout( resolve, 50 ) );
	assert.equal( output.length, count );
} );

test( 'reusing a local venv rejects missing executables', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-quick-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const creds = { TOOLFORGE_TOOL_NAME: 'novem-test', TOOLFORGE_WEBSERVICE_TYPE: 'python3.13' };
	const calls = [];
	const build = ( ...args ) => calls.push( args );
	assert.throws( () => deploy.preparePythonDependencies( creds, false, temp, build ), /missing python.*--pip-install/ );
	write( temp, 'venv/bin/python', 'python' );
	assert.throws( () => deploy.preparePythonDependencies( creds, false, temp, build ), /missing celery.*--pip-install/ );
	write( temp, 'venv/bin/celery', 'celery' );
	deploy.preparePythonDependencies( creds, false, temp, build );
	assert.deepEqual( calls, [] );
	deploy.preparePythonDependencies( creds, true, temp, build );
	assert.deepEqual( calls, [ [ 'novem-test', 'python3.13', temp ] ] );
} );

test( 'reusing a local venv rejects one older than requirements.txt', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-quick-stale-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const creds = { TOOLFORGE_TOOL_NAME: 'novem-test', TOOLFORGE_WEBSERVICE_TYPE: 'python3.13' };
	write( temp, 'venv/bin/python', 'python' );
	write( temp, 'venv/bin/celery', 'celery' );
	write( temp, 'src/requirements.txt', 'kombu==5.6.2' );
	const old = new Date( Date.now() - 60000 );
	fs.utimesSync( path.join( temp, 'venv', 'bin', 'python' ), old, old );
	assert.throws( () => deploy.preparePythonDependencies( creds, false, temp, () => {} ), /requirements\.txt is newer.*--pip-install/ );
	fs.utimesSync( path.join( temp, 'src', 'requirements.txt' ), old, old );
	fs.utimesSync( path.join( temp, 'venv', 'bin', 'python' ), new Date(), new Date() );
	deploy.preparePythonDependencies( creds, false, temp, () => {} );
} );

test( 'retries API readiness failures and requires HTTP 200', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-readiness-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const bin = path.join( temp, 'bin' );
	const countFile = path.join( temp, 'count' );
	write( bin, 'curl', [
		'#!/bin/sh',
		'count=0',
		'if [ -f "$COUNT_FILE" ]; then read -r count < "$COUNT_FILE"; fi',
		'count=$((count + 1))',
		'printf "%s\\n" "$count" > "$COUNT_FILE"',
		'if [ "$count" -le "$FAIL_COUNT" ]; then printf "%s" "$MOCK_STATUS"; exit "$MOCK_EXIT"; fi',
		'printf 200',
		''
	].join( '\n' ) );
	write( bin, 'sleep', '#!/bin/sh\nexit 0\n' );
	fs.chmodSync( path.join( bin, 'curl' ), 0o755 );
	fs.chmodSync( path.join( bin, 'sleep' ), 0o755 );
	const gitPath = run( 'git', [ '--exec-path' ] ).trim();
	const bash = process.platform === 'win32' ?
		path.resolve( gitPath, '..', '..', '..', 'bin', 'bash.exe' ) : 'bash';
	const shellBin = process.platform === 'win32' ? run( bash, [ '-c', 'cygpath -u "$1"', '_', bin ] ).trim() : bin;
	const command = `PATH="${ shellBin }:$PATH"; ${ deploy.publicApiReadinessCommand( 'novem-test' ) }`;
	for ( const scenario of [
		{ failures: 2, status: '404', exit: '22', expectedAttempts: 3, success: true },
		{ failures: 1, status: '302', exit: '0', expectedAttempts: 2, success: true },
		{ failures: 20, status: '404', exit: '22', expectedAttempts: 20, success: false }
	] ) {
		fs.rmSync( countFile, { force: true } );
		const result = spawnSync( bash, [ '-c', command ], {
			env: { ...process.env, COUNT_FILE: countFile, FAIL_COUNT: String( scenario.failures ), MOCK_STATUS: scenario.status, MOCK_EXIT: scenario.exit },
			encoding: 'utf8'
		} );
		assert.equal( result.status === 0, scenario.success, result.stderr );
		assert.equal( Number( fs.readFileSync( countFile, 'utf8' ) ), scenario.expectedAttempts );
		if ( scenario.success ) {
			assert.match( result.stdout, /Success: the public API is responding \(HTTP 200\)\.\n$/ );
		} else {
			assert.match( result.stderr, /did not become ready after 20 attempts.*404/ );
			assert.doesNotMatch( result.stdout, /Success/ );
		}
	}
} );

test( 'shows diagnostics and replaces a webservice pod that fails to start', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-web-rollout-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const bin = path.join( temp, 'bin' );
	const trace = path.join( temp, 'trace' );
	write( bin, 'kubectl', [
		'#!/bin/sh',
		'printf "%s\\n" "$*" >> "$TRACE"',
		'case "$1 $2" in',
		'  "rollout status") [ "$(grep -c "^rollout status" "$TRACE")" -gt "$FAILED_ROLLOUTS" ];;',
		'  "get pods") case "$*" in *jsonpath*) printf "web-old true\\n$UNREADY_PODS";; *) echo "pod table";; esac;;',
		'  "describe pod") printf "Name: %s\\n    State: Waiting\\n    Last State: Terminated\\n      Exit Code: 1\\n    Restart Count: 5\\nVolumes: none\\n" "$3";;',
		'  "get events") echo "Back-off restarting failed container";;',
		'  "logs web-new") echo "crash message";;',
		'esac',
		''
	].join( '\n' ) );
	fs.chmodSync( path.join( bin, 'kubectl' ), 0o755 );
	const gitPath = run( 'git', [ '--exec-path' ] ).trim();
	const bash = process.platform === 'win32' ?
		path.resolve( gitPath, '..', '..', '..', 'bin', 'bash.exe' ) : 'bash';
	const shellBin = process.platform === 'win32' ? run( bash, [ '-c', 'cygpath -u "$1"', '_', bin ] ).trim() : bin;
	const command = `PATH="${ shellBin }:$PATH"; set -o pipefail; kube() { kubectl "$@"; }; ${ deploy.webserviceRolloutCommand( 'novem-test' ) } && echo "next step"`;
	const crashingPod = 'web-new false\\n';
	for ( const scenario of [
		{ failedRollouts: 0, unreadyPods: '', rollouts: 1, deletes: 0, success: true },
		{ failedRollouts: 1, unreadyPods: crashingPod, rollouts: 2, deletes: 1, success: true },
		{ failedRollouts: 2, unreadyPods: crashingPod, rollouts: 2, deletes: 1, success: false },
		{ failedRollouts: 1, unreadyPods: '', rollouts: 1, deletes: 0, success: false }
	] ) {
		fs.writeFileSync( trace, '' );
		const result = spawnSync( bash, [ '-c', command ], {
			env: { ...process.env, TRACE: trace, FAILED_ROLLOUTS: String( scenario.failedRollouts ), UNREADY_PODS: scenario.unreadyPods },
			encoding: 'utf8'
		} );
		const calls = fs.readFileSync( trace, 'utf8' );
		assert.equal( result.status === 0, scenario.success, result.stderr );
		assert.equal( result.stdout.includes( 'next step' ), scenario.success );
		assert.equal( ( calls.match( /^rollout status/gm ) || [] ).length, scenario.rollouts );
		assert.equal( ( calls.match( /^delete pod web-new --wait=false$/gm ) || [] ).length, scenario.deletes );
		assert.doesNotMatch( calls, /^(delete|describe|logs).*web-old/m );
		assert.equal( result.stderr.includes( 'Only the webservice restart failed.' ), !scenario.success );
		if ( scenario.unreadyPods ) {
			assert.match( result.stderr, /Exit Code: 1/ );
			assert.match( result.stderr, /Back-off restarting failed container/ );
			assert.match( result.stderr, /crash message/ );
			assert.doesNotMatch( result.stderr, /Volumes/ );
		}
	}
} );

test( 'deployment preserves remote protected paths except tracked local files', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-deploy-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const local = path.join( temp, 'local' );
	const home = path.join( temp, 'home' );
	const archive = path.join( temp, 'deploy.tar' );
	fs.mkdirSync( local );
	fs.mkdirSync( home );
	run( 'git', [ 'init', '-q' ], { cwd: local } );
	write( local, '.kube/tracked', 'tracked replacement' );
	write( local, '.bashrc', 'tracked bashrc' );
	write( local, 'tracked.txt', 'tracked' );
	run( 'git', [ 'add', '.kube/tracked', '.bashrc', 'tracked.txt' ], { cwd: local } );
	write( local, '.kube/local-only', 'do not upload' );
	write( local, '.profile', 'do not upload' );
	write( local, 'logs/local-only', 'do not upload' );
	write( local, 'untracked.txt', 'untracked' );
	write( local, 'folder with spaces/file.txt', 'spaces' );
	write( local, '.gitignore', 'ignored.txt\nignored-cache/\nwww/python/venv/\n' );
	write( local, 'ignored.txt', 'not uploaded' );
	write( local, 'ignored-cache/tracked.txt', 'tracked despite ignore' );
	write( local, 'ignored-cache/untracked.txt', 'not uploaded' );
	run( 'git', [ 'add', '-f', 'ignored-cache/tracked.txt' ], { cwd: local } );
	write( local, '.tox/.gitignore', '*\n' );
	write( local, '.tox/cache/file', 'not uploaded' );
	write( local, 'scripts/credentials.txt', 'secret' );
	write( local, 'www/python/venv/bin/celery', '#!/bin/sh\n' );
	fs.mkdirSync( path.join( local, 'empty directory' ) );
	write( home, '.kube/tracked', 'old tracked' );
	write( home, '.kube/keep', 'keep' );
	write( home, '.toolskube/keep', 'toolskube' );
	write( home, '.profile', 'remote profile' );
	write( home, '.bashrc', 'old bashrc' );
	write( home, '.bash_history', 'history' );
	write( home, '.bash_logout', 'logout' );
	write( home, 'replica.my.cnf', 'database config' );
	write( home, 'logs/keep', 'remote log' );
	write( home, '.hidden-old', 'delete' );
	write( home, 'old/file', 'delete' );

	deploy.createArchive( local, archive, true );
	const gitPath = run( 'git', [ '--exec-path' ] ).trim();
	const bash = process.platform === 'win32' ?
		path.resolve( gitPath, '..', '..', '..', 'bin', 'bash.exe' ) : 'bash';
	const deploymentOutput = run( bash, [ '-c', deploy.deploymentCommand( true, true ) ], {
		env: { ...process.env, HOME: home },
		input: fs.readFileSync( archive ),
		encoding: null
	} );
	const deploymentMilestones = [
		'Removing existing unprotected files...',
		'Extracting deployment archive...',
		'Restoring virtual environment executable permissions...',
		'Remote file deployment complete.'
	];
	let previousMilestone = -1;
	for ( const milestone of deploymentMilestones ) {
		const currentMilestone = deploymentOutput.indexOf( milestone );
		assert.ok( currentMilestone > previousMilestone, `missing or out-of-order milestone: ${ milestone }` );
		previousMilestone = currentMilestone;
	}

	const read = ( name ) => fs.readFileSync( path.join( home, name ), 'utf8' );
	assert.equal( read( '.kube/tracked' ), 'tracked replacement' );
	assert.equal( read( '.kube/keep' ), 'keep' );
	assert.equal( read( '.toolskube/keep' ), 'toolskube' );
	assert.equal( read( '.bashrc' ), 'tracked bashrc' );
	assert.equal( read( '.profile' ), 'remote profile' );
	assert.equal( read( '.bash_history' ), 'history' );
	assert.equal( read( '.bash_logout' ), 'logout' );
	assert.equal( read( 'replica.my.cnf' ), 'database config' );
	assert.equal( read( 'logs/keep' ), 'remote log' );
	assert.equal( read( 'untracked.txt' ), 'untracked' );
	assert.equal( read( 'ignored-cache/tracked.txt' ), 'tracked despite ignore' );
	assert.equal( read( 'folder with spaces/file.txt' ), 'spaces' );
	assert.equal( read( 'www/python/venv/bin/celery' ), '#!/bin/sh\n' );
	if ( process.platform !== 'win32' ) {
		assert.ok( fs.statSync( path.join( home, 'www/python/venv/bin/celery' ) ).mode & 0o111 );
	}
	assert.equal( fs.statSync( path.join( home, 'empty directory' ) ).isDirectory(), true );
	for ( const name of [ '.kube/local-only', 'logs/local-only', '.hidden-old', 'old', 'scripts/credentials.txt', 'ignored.txt', 'ignored-cache/untracked.txt', '.tox' ] ) {
		assert.equal( fs.existsSync( path.join( home, name ) ), false, name );
	}
} );

test( 'venv upload and replacement are opt-in for both deployment paths', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-venv-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const local = path.join( temp, 'local' );
	const archive = path.join( temp, 'deploy.tar' );
	fs.mkdirSync( local );
	run( 'git', [ 'init', '-q' ], { cwd: local } );
	write( local, 'www/python/venv/bin/python', 'local python' );
	write( local, 'www/python/venv/bin/celery', 'local celery' );
	write( local, 'www/python/src/app.py', 'new code' );
	run( 'git', [ 'add', '-f', 'www/python/venv/bin/python' ], { cwd: local } );
	const gitPath = run( 'git', [ '--exec-path' ] ).trim();
	const bash = process.platform === 'win32' ?
		path.resolve( gitPath, '..', '..', '..', 'bin', 'bash.exe' ) : 'bash';

	for ( const reupload of [ false, true ] ) {
		deploy.createArchive( local, archive, reupload );
		const entries = run( 'tar', [ '-tf', archive ] );
		assert.equal( entries.includes( 'www/python/venv/' ), reupload );
		for ( const rebuild of [ false, true ] ) {
			const home = path.join( temp, `home-${ reupload }-${ rebuild }` );
			write( home, 'www/python/venv/bin/python', 'remote python' );
			write( home, 'www/python/venv/old-package', 'remote-only package' );
			write( home, 'www/python/src/app.py', 'old code' );
			write( home, 'www/old-file', 'old file' );
			run( bash, [ '-c', deploy.deploymentCommand( rebuild, reupload ) ], {
				env: { ...process.env, HOME: home },
				input: fs.readFileSync( archive ),
				encoding: null
			} );
			assert.equal( fs.readFileSync( path.join( home, 'www/python/src/app.py' ), 'utf8' ), 'new code' );
			assert.equal( fs.readFileSync( path.join( home, 'www/python/venv/bin/python' ), 'utf8' ), reupload ? 'local python' : 'remote python' );
			assert.equal( fs.existsSync( path.join( home, 'www/python/venv/old-package' ) ), !reupload );
			assert.equal( fs.existsSync( path.join( home, 'www/old-file' ) ), !rebuild );
		}
	}
} );

test( 'archive creation fails if tracked files cannot be determined', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-deploy-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	assert.throws( () => deploy.createArchive( temp, path.join( temp, 'deploy.tar' ) ), /Could not list tracked files/ );
} );

test( 'accepts production targets and rejects unsafe image names before deployment', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-credentials-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const key = path.join( temp, 'key' );
	const credentials = path.join( temp, 'credentials.txt' );
	write( temp, 'key', 'test key' );
	const config = ( tool, image ) => [
		'TOOLFORGE_USERNAME=test',
		`TOOLFORGE_SSH_KEY_PATH=${ key }`,
		`TOOLFORGE_TOOL_NAME=${ tool }`,
		`TOOLFORGE_WEBSERVICE_TYPE=${ image }`,
		'REDIS_PASSWORD=test-password'
	].join( '\n' );
	fs.writeFileSync( credentials, config( 'refill-api', 'python3.11' ) );
	assert.equal( deploy.loadCredentials( credentials ).TOOLFORGE_TOOL_NAME, 'refill-api' );
	fs.writeFileSync( credentials, config( 'novem-test', 'python3.11;whoami' ) );
	assert.throws( () => deploy.loadCredentials( credentials ), /must be a Python 3 image name/ );
	fs.writeFileSync( credentials, config( 'novem-test', 'python3.13' ) );
	assert.equal( deploy.loadCredentials( credentials ).TOOLFORGE_WEBSERVICE_TYPE, 'python3.13' );
} );

test( 'builds a Python 3.13 virtual environment with Docker before replacing the old one', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-deploy-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const pythonDir = path.join( temp, 'www', 'python' );
	const venv = path.join( pythonDir, 'venv' );
	const dockerCalls = [];
	write( temp, 'www/python/venv/old-file', 'old environment' );

	deploy.buildPythonDependencies( 'novem-test', 'python3.13', pythonDir, ( args, toolName, webserviceType ) => {
		dockerCalls.push( { args, toolName, webserviceType } );
		if ( args[ 1 ] === 'run' ) {
			write( temp, 'www/python/venv/new-file', 'new environment' );
		}
	} );

	assert.deepEqual( dockerCalls[ 0 ].args, [ 'compose', 'build', 'refill-api' ] );
	assert.deepEqual( dockerCalls[ 1 ].args.slice( 0, 5 ), [ 'compose', 'run', '--rm', 'refill-api', 'bash' ] );
	assert.ok( dockerCalls.every( ( call ) => call.toolName === 'novem-test' ) );
	assert.ok( dockerCalls.every( ( call ) => call.webserviceType === 'python3.13' ) );
	assert.match( dockerCalls[ 1 ].args[ 6 ], /venv=\/data\/project\/novem-test\/www\/python\/venv/ );
	assert.match( dockerCalls[ 1 ].args[ 6 ], /python3\.13 -m venv --copies/ );
	assert.match( dockerCalls[ 1 ].args[ 6 ], /pip install -r \/data\/project\/novem-test\/www\/python\/src\/requirements\.txt/ );
	assert.equal( fs.existsSync( path.join( venv, 'old-file' ) ), false );
	assert.equal( fs.readFileSync( path.join( venv, 'new-file' ), 'utf8' ), 'new environment' );
	assert.equal( fs.existsSync( path.join( pythonDir, `.venv-backup-${ process.pid }` ) ), false );
} );

test( 'restores the previous Python environment if Docker setup fails', ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-deploy-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const pythonDir = path.join( temp, 'www', 'python' );
	const venv = path.join( pythonDir, 'venv' );
	write( temp, 'www/python/venv/old-file', 'old environment' );

	assert.throws( () => deploy.buildPythonDependencies( 'novem-test', 'python3.13', pythonDir, ( args ) => {
		if ( args[ 1 ] === 'run' ) {
			write( temp, 'www/python/venv/partial-file', 'partial environment' );
			throw new Error( 'Docker setup failed' );
		}
	} ), /Docker setup failed/ );

	assert.equal( fs.readFileSync( path.join( venv, 'old-file' ), 'utf8' ), 'old environment' );
	assert.equal( fs.existsSync( path.join( venv, 'partial-file' ) ), false );
	assert.equal( fs.existsSync( path.join( pythonDir, `.venv-backup-${ process.pid }` ) ), false );
} );

for ( const toolName of [ 'novem-test', 'refill-api' ] ) {
test( `safely rebuilds managed infrastructure for ${ toolName }`, ( t ) => {
	const temp = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-lifecycle-test-' ) );
	t.after( () => fs.rmSync( temp, { recursive: true, force: true } ) );
	const local = path.join( temp, 'local' );
	const home = path.join( temp, toolName );
	const bin = path.join( temp, 'bin' );
	const archive = path.join( temp, 'deploy.tar' );
	const trace = path.join( temp, 'trace' );
	const captured = path.join( temp, 'password' );
	fs.mkdirSync( local );
	fs.mkdirSync( home );
	run( 'git', [ 'init', '-q' ], { cwd: local } );
	write( local, 'new-file', 'deployed' );
	write( home, 'old-file', 'still present during stop' );
	write( home, 'new-file', 'previous version' );
	write( home, 'www/python/venv/bin/python', 'remote python' );
	write( home, 'www/python/venv/bin/celery', 'remote celery' );
	deploy.createArchive( local, archive );

	write( bin, 'webservice', '#!/bin/sh\nprintf "webservice %s\\n" "$*" >> "$TRACE"\nread -r ignored || :\n' );
	write( bin, 'id', '#!/bin/sh\nprintf "%s\\n" "${MOCK_USER:-tools.$TOOL_NAME}"\n' );
	write( bin, 'kubectl', [
		'#!/bin/sh',
		'printf "kubectl %s\\n" "$*" >> "$TRACE"',
		'if [ "$1" = config ]; then case "$*" in *contexts*) printf "%s" "${MOCK_NAMESPACE:-tool-$TOOL_NAME}";; *) printf "%s" "tool-$TOOL_NAME other";; esac; exit; fi',
		'[ "$1" = "--namespace=tool-$TOOL_NAME" ] || exit 8',
		'shift',
		'if [ "$FAIL_ON" = "kubectl $1 $2" ]; then exit 7; fi',
		'if [ "$1 $2" = "exec deployment/redis" ]; then printf "%s\\n" "${MOCK_REDIS_PING:-PONG}"; exit; fi',
		'if [ "$1 $2" = "rollout restart" ] && [ "$(cat "$HOME/new-file")" != deployed ]; then exit 4; fi',
		'if [ "$1 $2" = "get deployments" ] && [ "$3" = "-l" ]; then',
		'  case "$5" in --field-selector=metadata.name=*) target=${5#--field-selector=metadata.name=};; *) echo "missing name field selector" >&2; exit 9;; esac',
		'  if [ -n "$FIRST_RUN" ] || [ -n "$NO_RESOURCES" ] || [ "$target" = "$FOREIGN_JOB" ] || { [ "$target" = "$TOOL_NAME" ] && [ -n "$FOREIGN_WEB" ]; }; then exit; fi',
		'  case "$target:$4" in',
		'    "$TOOL_NAME:app.kubernetes.io/managed-by=webservice,name=$TOOL_NAME"|"redis:app.kubernetes.io/created-by=$TOOL_NAME,app.kubernetes.io/managed-by=toolforge-jobs-framework,app.kubernetes.io/name=redis"|"refill-worker:app.kubernetes.io/created-by=$TOOL_NAME,app.kubernetes.io/managed-by=toolforge-jobs-framework,app.kubernetes.io/name=refill-worker") echo "deployment.apps/$target";;',
		'    *) echo "unexpected ownership selector" >&2; exit 9;;',
		'  esac',
		'  exit',
		'fi',
		'if [ "$1 $2" = "get deployment" ]; then',
		'  case "$*" in *" -l "*) echo "name cannot be provided when a selector is specified" >&2; exit 9;; esac',
		'  if [ "$3" = "$TOOL_NAME-worker" ]; then if [ -n "$LEGACY" ]; then echo "deployment.apps/$TOOL_NAME-worker"; fi; exit; fi',
		'  if [ -n "$FIRST_RUN" ] || [ -n "$NO_RESOURCES" ]; then exit; fi',
		'  echo "deployment.apps/$3"',
		'fi',
		''
	].join( '\n' ) );
	write( bin, 'curl', '#!/bin/sh\nprintf "curl %s\\n" "$*" >> "$TRACE"\nprintf 200\n' );
	write( bin, 'sleep', '#!/bin/sh\nexit 0\n' );
	write( bin, 'toolforge', [
		'#!/bin/sh',
		'printf "toolforge %s\\n" "$*" >> "$TRACE"',
		'if [ "$1 $2" = "jobs delete" ] && [ ! -f "$HOME/old-file" ]; then exit 2; fi',
		'if [ "$1 $2" = "jobs list" ]; then if [ -z "$FIRST_RUN" ] && [ -z "$NO_RESOURCES" ]; then printf "| redis | continuous | running |\\n| refill-worker | continuous | running |\\n| unrelated | continuous | running |\\n"; fi; fi',
		'if [ "$1 $2" = "envvars list" ]; then printf "name value\\n"; if [ -z "$FIRST_RUN" ]; then printf "REDIS_PASSWORD old\\nCELERY_CONFIG_MODULE old\\n"; fi; fi',
		'if [ "$1 $2" = "envvars delete" ] && [ "$3" != "--yes-im-sure" ]; then echo "Aborted!" >&2; exit 1; fi',
		'if [ "$1 $2 $3" = "envvars create REDIS_PASSWORD" ]; then cat > "$CAPTURED"; echo "secret output must be suppressed"; fi',
		'if [ "$FAIL_ON" = "$1 $2 $3" ]; then exit 3; fi',
		''
	].join( '\n' ) );
	for ( const file of [ 'webservice', 'kubectl', 'toolforge', 'curl', 'sleep', 'id' ] ) {
		fs.chmodSync( path.join( bin, file ), 0o755 );
	}
	const gitPath = run( 'git', [ '--exec-path' ] ).trim();
	const bash = process.platform === 'win32' ?
		path.resolve( gitPath, '..', '..', '..', 'bin', 'bash.exe' ) : 'bash';
	const shellBin = process.platform === 'win32' ? run( bash, [ '-c', 'cygpath -u "$1"', '_', bin ] ).trim() : bin;
	const shellTemp = process.platform === 'win32' ? run( bash, [ '-c', 'cygpath -u "$1"', '_', temp ] ).trim() : temp;
	const shellHome = `${ shellTemp }/${ toolName }`;
	const secret = 'secret $with ! symbols';
	const command = `PATH="${ shellBin }:$PATH"; ${ deploy.toolforgeDeploymentCommand( toolName, 'python3.13', true, false, shellTemp ) }`;
	const env = { ...process.env, HOME: shellHome, TRACE: trace, CAPTURED: captured, TOOL_NAME: toolName };
	const restartCommand = `PATH="${ shellBin }:$PATH"; ${ deploy.toolforgeDeploymentCommand( toolName, 'python3.13', false, false, shellTemp ) }`;
	// Git Bash on Windows truncates long -c arguments, so run the commands from files.
	write( temp, 'rebuild.sh', command );
	write( temp, 'restart.sh', restartCommand );
	const rebuildScript = `${ shellTemp }/rebuild.sh`;
	const restartScript = `${ shellTemp }/restart.sh`;
	const restart = spawnSync( bash, [ restartScript ], {
		env,
		input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
		encoding: 'utf8'
	} );
	assert.equal( restart.status, 0, restart.stderr );
	assert.equal( fs.readFileSync( path.join( home, 'old-file' ), 'utf8' ), 'still present during stop' );
	assert.equal( fs.readFileSync( path.join( home, 'new-file' ), 'utf8' ), 'deployed' );
	assert.equal( fs.readFileSync( path.join( home, 'www/python/venv/bin/python' ), 'utf8' ), 'remote python' );
	assert.equal( fs.existsSync( captured ), false );
	const restartCalls = fs.readFileSync( trace, 'utf8' );
	assert.match( restartCalls, /rollout status deployment\/redis/ );
	assert.match( restartCalls, /exec deployment\/redis .*-- \/cnb\/lifecycle\/launcher -- sh -c .*redis-cli -h redis --raw ping/ );
	assert.ok( restartCalls.indexOf( 'exec deployment/redis' ) < restartCalls.indexOf( 'rollout restart deployment/refill-worker' ) );
	assert.match( restartCalls, /rollout restart deployment\/refill-worker/ );
	assert.match( restartCalls, new RegExp( `rollout restart deployment/${ toolName }` ) );
	assert.ok( restartCalls.indexOf( 'rollout restart deployment/refill-worker' ) < restartCalls.indexOf( `rollout restart deployment/${ toolName }` ) );
	assert.match( restartCalls, /rollout status deployment\/refill-worker/ );
	assert.match( restartCalls, new RegExp( `rollout status deployment/${ toolName }` ) );
	assert.doesNotMatch( restartCalls, /toolforge jobs (delete|run|restart)|toolforge envvars|webservice / );
	assert.doesNotMatch( restart.stdout, /Removing existing unprotected files/ );

	fs.rmSync( path.join( home, 'www/python/venv/bin/python' ) );
	for ( const checkedScript of [ restartScript, rebuildScript ] ) {
		fs.writeFileSync( trace, '' );
		const refused = spawnSync( bash, [ checkedScript ], {
			env,
			input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
			encoding: 'utf8'
		} );
		assert.notEqual( refused.status, 0 );
		assert.match( refused.stderr, /Remote virtual environment.*--reupload-venv/ );
		assert.doesNotMatch( refused.stdout, /REFILL_DEPLOY_ARCHIVE_READY/ );
		assert.equal( fs.readFileSync( trace, 'utf8' ), '' );
		assert.equal( fs.readFileSync( path.join( home, 'old-file' ), 'utf8' ), 'still present during stop' );
	}
	write( home, 'www/python/venv/bin/python', 'remote python' );

	for ( const failure of [
		{ options: { FIRST_RUN: 'yes' }, message: /Managed webservice not found/ },
		{ options: { FOREIGN_JOB: 'refill-worker' }, message: /Managed refill-worker job not found/ },
		{ options: { LEGACY: 'yes' }, message: /Legacy deployments require a separate migration/ },
		{ options: { FOREIGN_JOB: 'redis' }, message: /Managed Redis job not found/ },
		{ options: { FAIL_ON: 'kubectl rollout status' }, message: /Redis did not pass its rollout/ },
		{ options: { FAIL_ON: 'kubectl exec deployment/redis' }, message: /Redis did not pass its rollout or authenticated ping/ },
		{ options: { MOCK_REDIS_PING: 'NOAUTH Authentication required.' }, message: /authenticated ping; refusing to replace files\.\nNOAUTH Authentication required\./ }
	] ) {
		write( home, 'old-file', 'preserve on mismatch' );
		write( home, 'new-file', 'preserve before preflight' );
		fs.writeFileSync( trace, '' );
		const refused = spawnSync( bash, [ restartScript ], {
			env: { ...env, ...failure.options },
			input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
			encoding: 'utf8'
		} );
		assert.notEqual( refused.status, 0 );
		assert.match( refused.stderr, failure.message );
		assert.doesNotMatch( refused.stdout, /REFILL_DEPLOY_ARCHIVE_READY/ );
		assert.equal( fs.readFileSync( path.join( home, 'old-file' ), 'utf8' ), 'preserve on mismatch' );
		assert.equal( fs.readFileSync( path.join( home, 'new-file' ), 'utf8' ), 'preserve before preflight' );
		assert.doesNotMatch( fs.readFileSync( trace, 'utf8' ), /jobs restart|rollout restart/ );
	}
	fs.writeFileSync( trace, '' );
	const restartFailed = spawnSync( bash, [ restartScript ], {
		env: { ...env, FAIL_ON: 'kubectl rollout restart' },
		input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
		encoding: 'utf8'
	} );
	assert.notEqual( restartFailed.status, 0 );
	assert.doesNotMatch( fs.readFileSync( trace, 'utf8' ), new RegExp( `rollout restart deployment/${ toolName }|jobs delete|envvars` ) );
	write( home, 'old-file', 'still present during stop' );
	fs.writeFileSync( trace, '' );
	const result = spawnSync( bash, [ rebuildScript ], {
		env,
		input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
		encoding: 'utf8'
	} );
	assert.equal( result.status, 0, result.stderr );
	assert.equal( fs.readFileSync( captured, 'utf8' ), secret );
	assert.doesNotMatch( result.stdout, /secret/ );
	assert.doesNotMatch( result.stderr, /secret/ );
	assert.equal( fs.readFileSync( path.join( home, 'new-file' ), 'utf8' ), 'deployed' );
	assert.equal( fs.readFileSync( path.join( home, 'www/python/venv/bin/python' ), 'utf8' ), 'remote python' );
	const calls = fs.readFileSync( trace, 'utf8' );
	assert.doesNotMatch( calls, /secret/ );
	assert.ok( calls.indexOf( 'webservice python3.13 stop' ) < calls.indexOf( 'toolforge jobs run --image tool-containers/redis:latest' ) );
	assert.ok( calls.indexOf( 'toolforge jobs delete refill-worker' ) < calls.indexOf( 'toolforge jobs run --image python3.13' ) );
	assert.doesNotMatch( calls, /toolforge jobs delete unrelated/ );
	assert.ok( calls.indexOf( 'toolforge envvars delete --yes-im-sure REDIS_PASSWORD' ) < calls.indexOf( 'toolforge envvars create REDIS_PASSWORD' ) );
	assert.ok( calls.indexOf( 'toolforge jobs run --image python3.13' ) < calls.indexOf( 'webservice python3.13 start' ) );
	assert.match( calls, new RegExp( `--namespace=tool-${ toolName }` ) );
	assert.ok( calls.includes( `/data/project/${ toolName }/www/python/venv/bin/python` ) );
	assert.ok( calls.includes( `-Q refill-${ toolName }` ) );
	assert.match( calls, /toolforge jobs run .* --concurrency=4 .* --mem 2Gi .* refill-worker/ );
	assert.match( calls, /toolforge jobs run .* --health-check-script find \/tmp\/refill-worker-heartbeat -mmin -2 \| grep -q \. --continuous .* refill-worker/ );
	assert.ok( calls.includes( `https://${ toolName }.toolforge.org/` ) );

	write( home, 'old-file', 'preserve on failure' );
	fs.writeFileSync( trace, '' );
	const failed = spawnSync( bash, [ rebuildScript ], {
		env: { ...env, FAIL_ON: 'jobs delete refill-worker' },
		input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
		encoding: 'utf8'
	} );
	assert.notEqual( failed.status, 0 );
	assert.equal( fs.readFileSync( path.join( home, 'old-file' ), 'utf8' ), 'preserve on failure' );
	assert.doesNotMatch( fs.readFileSync( trace, 'utf8' ), /envvars delete|jobs run|webservice python3\.13 start/ );

	fs.writeFileSync( trace, '' );
	const noWorker = spawnSync( bash, [ rebuildScript ], {
		env: { ...env, FAIL_ON: 'kubectl exec deployment/refill-worker' },
		input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
		encoding: 'utf8'
	} );
	assert.notEqual( noWorker.status, 0 );
	assert.match( noWorker.stderr, /Celery did not respond/ );
	assert.doesNotMatch( fs.readFileSync( trace, 'utf8' ), /webservice python3\.13 start/ );

	write( home, 'old-file', 'old content' );
	fs.writeFileSync( trace, '' );
	const firstRun = spawnSync( bash, [ rebuildScript ], {
		env: { ...env, FIRST_RUN: 'yes' },
		input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
		encoding: 'utf8'
	} );
	assert.equal( firstRun.status, 0, firstRun.stderr );
	const firstRunCalls = fs.readFileSync( trace, 'utf8' );
	assert.doesNotMatch( firstRunCalls, /webservice python3\.13 stop|envvars delete/ );
	assert.match( firstRunCalls, /webservice python3\.13 start/ );

	fs.writeFileSync( trace, '' );
	const retry = spawnSync( bash, [ rebuildScript ], {
		env: { ...env, NO_RESOURCES: 'yes' },
		input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
		encoding: 'utf8'
	} );
	assert.equal( retry.status, 0, retry.stderr );
	const retryCalls = fs.readFileSync( trace, 'utf8' );
	assert.doesNotMatch( retryCalls, /webservice python3\.13 stop|jobs delete/ );
	assert.match( retryCalls, /envvars delete --yes-im-sure REDIS_PASSWORD/ );
	assert.match( retryCalls, /envvars create REDIS_PASSWORD/ );
	assert.match( retryCalls, /webservice python3\.13 start/ );

	for ( const failure of [
		{ options: { MOCK_USER: 'tools.other' }, message: /Wrong Toolforge account/ },
		{ options: { HOME: shellTemp }, message: /Wrong tool home/ },
		{ options: { MOCK_NAMESPACE: 'tool-other' }, message: /Wrong Kubernetes namespace/ },
		{ options: { LEGACY: 'yes' }, message: /Legacy deployments require a separate migration/ },
		{ options: { FOREIGN_WEB: 'yes' }, message: /web deployment is not managed by webservice/ },
		{ options: { FOREIGN_JOB: 'redis' }, message: /not an identified Toolforge job/ }
	] ) {
		write( home, 'old-file', 'preserve on mismatch' );
		fs.writeFileSync( trace, '' );
		const refused = spawnSync( bash, [ rebuildScript ], {
			env: { ...env, ...failure.options },
			input: Buffer.concat( [ Buffer.from( secret + '\n' ), fs.readFileSync( archive ) ] ),
			encoding: 'utf8'
		} );
		assert.notEqual( refused.status, 0 );
		assert.match( refused.stderr, failure.message );
		assert.equal( fs.readFileSync( path.join( home, 'old-file' ), 'utf8' ), 'preserve on mismatch' );
		assert.doesNotMatch( fs.readFileSync( trace, 'utf8' ), /webservice python3\.13 stop|jobs delete|envvars delete/ );
	}
} );
}
