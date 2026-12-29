'use strict';

const assert = require( 'node:assert/strict' );
const fs = require( 'node:fs' );
const os = require( 'node:os' );
const path = require( 'node:path' );
const { spawnSync } = require( 'node:child_process' );
const { test } = require( 'node:test' );

function findBash() {
	if ( process.platform !== 'win32' ) {
		return 'bash';
	}
	const gitPath = spawnSync( 'git', [ '--exec-path' ], { encoding: 'utf8' } ).stdout.trim();
	return path.resolve( gitPath, '..', '..', '..', 'bin', 'bash.exe' );
}

// Runs fix-hang.sh with stand-ins for the Toolforge commands, and returns its output, the commands it ran, and the diagnostics it saved.
function fixHang( env = {} ) {
	const home = fs.mkdtempSync( path.join( os.tmpdir(), 'refill-fix-hang-' ) );
	try {
		const commands = {
			id: 'echo "${MOCK_USER:-tools.novem-test}"',
			sleep: 'exit 0',
			toolforge: 'echo "toolforge $*" >> "$HOME/trace"; echo "job list"',
			kubectl: [
				'echo "kubectl $*" >> "$HOME/trace"',
				'case "$*" in',
				'  *"get deployments"*"name=$MISSING_JOB -o name") ;;',
				'  *"get deployments"*) echo deployment.apps/found;;',
				'  *" llen "*) echo 1390;;',
				'  *"rollout restart"*) if [ -n "$FAIL_RESTART" ]; then exit 1; fi; touch "$HOME/restarted";;',
				'  *" ping") if [ -n "$NEVER_RESPONDS" ] || [ ! -f "$HOME/restarted" ]; then echo "No nodes replied"; exit 69; fi;;',
				'esac'
			].join( '\n' )
		};
		fs.mkdirSync( path.join( home, 'bin' ) );
		for ( const [ name, body ] of Object.entries( commands ) ) {
			fs.writeFileSync( path.join( home, 'bin', name ), `#!/bin/bash\n${ body }\n`, { mode: 0o755 } );
		}
		fs.writeFileSync( path.join( home, 'refill-worker.err' ), 'mingle: all alone\n' );
		const result = spawnSync( findBash(), [ '-c', 'export HOME="$PWD" PATH="$PWD/bin:$PATH"; exec bash "$0"', path.join( __dirname, '../../scripts/fix-hang.sh' ).replaceAll( '\\', '/' ) ], {
			cwd: home, encoding: 'utf8', env: { ...process.env, MISSING_JOB: 'none', ...env }
		} );
		const read = ( name ) => fs.existsSync( path.join( home, name ) ) ? fs.readFileSync( path.join( home, name ), 'utf8' ) : '';
		const report = fs.readdirSync( home ).find( ( name ) => name.startsWith( 'fix-hang-' ) );
		return { ...result, trace: read( 'trace' ), report: report ? read( report ) : '' };
	} finally {
		fs.rmSync( home, { recursive: true, force: true } );
	}
}

test( 'saves diagnostics, then restarts the worker and waits for it to respond', () => {
	const result = fixHang();
	assert.equal( result.status, 0, result.stderr );
	assert.match( result.stdout, /The worker is responding again/ );
	assert.match( result.report, /=== Queued tasks\n1390\n/ );
	assert.match( result.report, /=== Celery ping before the restart\nNo nodes replied\n\(command failed\)\n/ );
	assert.match( result.report, /mingle: all alone/ );
	assert.ok( result.trace.indexOf( ' llen ' ) < result.trace.indexOf( 'rollout restart deployment/refill-worker' ) );
	assert.doesNotMatch( result.trace, /rollout restart deployment\/(?!refill-worker)|delete|flush/ );
} );

test( 'refuses to run outside a supported tool account', () => {
	for ( const { env, message } of [
		{ env: { MOCK_USER: 'someone' }, message: /Run this as a tool account/ },
		{ env: { MISSING_JOB: 'refill-worker' }, message: /job refill-worker not found/ },
		{ env: { MISSING_JOB: 'redis' }, message: /job redis not found/ }
	] ) {
		const result = fixHang( env );
		assert.equal( result.status, 1 );
		assert.match( result.stderr, message );
		assert.doesNotMatch( result.trace, /rollout/ );
	}
} );

test( 'reports a failed restart or a worker that stays unresponsive', () => {
	const failed = fixHang( { FAIL_RESTART: 'yes' } );
	assert.equal( failed.status, 1 );
	assert.match( failed.stderr, /Could not restart the worker/ );

	const unresponsive = fixHang( { NEVER_RESPONDS: 'yes' } );
	assert.equal( unresponsive.status, 1 );
	assert.match( unresponsive.stderr, /mingle: all alone[^]*still does not respond/ );
} );
