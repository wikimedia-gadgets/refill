'use strict';
/* eslint-disable security/detect-non-literal-fs-filename */

const fs = require( 'node:fs' );
const os = require( 'node:os' );
const path = require( 'node:path' );
const { EventEmitter } = require( 'node:events' );

jest.mock( 'node:child_process', () => ( {
	spawn: jest.fn(),
	spawnSync: jest.fn()
} ) );

const { spawn, spawnSync } = require( 'node:child_process' );
const Deploy = require( '../../scripts/deploy.js' );

function temporaryDirectory( name ) {
	return fs.mkdtempSync( path.join( os.tmpdir(), name ) );
}

describe( 'Deploy', () => {
	beforeEach( () => {
		jest.clearAllMocks();
	} );

	test( 'reads config paths in the constructor', () => {
		const originalArgv = process.argv;
		process.argv = [ 'node', 'deploy.js' ];
		const deploy = new Deploy();
		process.argv = originalArgv;

		expect( deploy.frontendDir ).toBe( path.resolve( __dirname, '../..' ) );
		expect( deploy.distDir ).toBe( path.join( deploy.frontendDir, 'dist' ) );
		expect( deploy.credentialsPath ).toBe( path.join( deploy.frontendDir, 'scripts', 'credentials.txt' ) );
	} );

	test( 'loads and validates credentials', () => {
		const temp = temporaryDirectory( 'refill-deploy-test-' );
		const keyPath = path.join( temp, 'ssh-key' );
		fs.writeFileSync( keyPath, 'private-key' );
		fs.writeFileSync( path.join( temp, 'credentials.txt' ), [
			'TOOLFORGE_USERNAME=example',
			`TOOLFORGE_SSH_KEY_PATH=${ keyPath }`,
			'TOOLFORGE_TOOL_NAME=novem-test'
		].join( '\n' ) );
		const deploy = new Deploy();
		deploy.credentialsPath = path.join( temp, 'credentials.txt' );

		expect( deploy.loadCredentials() ).toEqual( {
			TOOLFORGE_USERNAME: 'example',
			TOOLFORGE_SSH_KEY_PATH: keyPath,
			TOOLFORGE_TOOL_NAME: 'novem-test'
		} );
		fs.rmSync( temp, { recursive: true, force: true } );
	} );

	test( 'rejects invalid tool names in credentials', () => {
		const temp = temporaryDirectory( 'refill-deploy-invalid-test-' );
		const keyPath = path.join( temp, 'ssh-key' );
		fs.writeFileSync( keyPath, 'private-key' );
		fs.writeFileSync( path.join( temp, 'credentials.txt' ), [
			'TOOLFORGE_USERNAME=example',
			`TOOLFORGE_SSH_KEY_PATH=${ keyPath }`,
			'TOOLFORGE_TOOL_NAME=Invalid Tool'
		].join( '\n' ) );
		const deploy = new Deploy();
		deploy.credentialsPath = path.join( temp, 'credentials.txt' );
		const exitSpy = jest.spyOn( process, 'exit' ).mockImplementation( () => undefined );
		const errorSpy = jest.spyOn( console, 'error' ).mockImplementation( () => undefined );

		deploy.loadCredentials();

		expect( exitSpy ).toHaveBeenCalledWith( 1 );
		expect( errorSpy ).toHaveBeenCalledWith( 'Error: TOOLFORGE_TOOL_NAME must contain only lowercase letters, digits and hyphens.' );

		exitSpy.mockRestore();
		errorSpy.mockRestore();
		fs.rmSync( temp, { recursive: true, force: true } );
	} );

	test.each( [
		[ [], [ 'npm run build' ] ],
		[ [ '--npm-install' ], [ 'npm install', 'npm run build' ] ]
	] )( 'deploy with arguments %j runs build commands %j', async ( args, commands ) => {
		spawnSync.mockReturnValue( { status: 0 } );
		const originalArgv = process.argv;
		let deploy;
		try {
			process.argv = [ 'node', 'deploy.js', ...args ];
			deploy = new Deploy();
		} finally {
			process.argv = originalArgv;
		}
		deploy.checkGitState = jest.fn().mockResolvedValue();
		deploy.loadCredentials = jest.fn().mockReturnValue( { TOOLFORGE_TOOL_NAME: 'example' } );
		deploy.promptHidden = jest.fn().mockResolvedValue( 'passphrase' );
		deploy.setupPassphrase = jest.fn().mockResolvedValue();
		deploy.secureKeyIfNeeded = jest.fn();
		deploy.deploy = jest.fn().mockResolvedValue();
		const existsSpy = jest.spyOn( fs, 'existsSync' ).mockReturnValue( true );
		const logSpy = jest.spyOn( console, 'log' ).mockImplementation( () => {} );

		try {
			await deploy.execute();

			expect( spawnSync.mock.calls ).toEqual( commands.map( ( command ) => [
				command, { cwd: deploy.frontendDir, stdio: 'inherit', shell: true }
			] ) );
			expect( deploy.promptHidden.mock.invocationCallOrder[ 0 ] ).toBeLessThan( spawnSync.mock.invocationCallOrder[ 0 ] );
			expect( deploy.setupPassphrase ).toHaveBeenCalledWith( 'passphrase' );
			expect( deploy.deploy ).toHaveBeenCalledTimes( 1 );
		} finally {
			existsSpy.mockRestore();
			logSpy.mockRestore();
		}
	} );

	function fakeGit( outputs ) {
		return jest.fn( ( args ) => outputs[ args[ 0 ] ] || { ok: true, stdout: '' } );
	}

	test.each( [
		[ 'an up-to-date master', {
			'rev-parse': { ok: true, stdout: 'master' },
			'rev-list': { ok: true, stdout: '0\t0' }
		}, [] ],
		[ 'another branch that is behind', {
			'rev-parse': { ok: true, stdout: 'feature' },
			'rev-list': { ok: true, stdout: '0\t3' }
		}, [ 'the current git branch is feature, not master', 'the current git branch is 3 commit(s) behind its upstream' ] ],
		[ 'a detached HEAD without an upstream', {
			'rev-parse': { ok: true, stdout: 'HEAD' },
			'rev-list': { ok: false, stdout: '' }
		}, [ 'git is in detached HEAD state, not on the master branch', 'the current git branch has no upstream to compare with' ] ],
		[ 'a master that has diverged and could not fetch', {
			'rev-parse': { ok: true, stdout: 'master' },
			fetch: { ok: false, stdout: '' },
			'rev-list': { ok: true, stdout: '2\t1' }
		}, [ 'could not fetch from the upstream, so the branch may be out of date', 'the current git branch has diverged from its upstream (2 local and 1 upstream commits differ)' ] ],
		[ 'a master that is ahead', {
			'rev-parse': { ok: true, stdout: 'master' },
			'rev-list': { ok: true, stdout: '4\t0' }
		}, [ 'the current git branch is 4 commit(s) ahead of its upstream' ] ]
	] )( 'gitWarnings for %s', ( _name, outputs, expected ) => {
		expect( new Deploy().gitWarnings( fakeGit( outputs ) ) ).toEqual( expected );
	} );

	test( 'checkGitState asks about each warning and continues when confirmed', async () => {
		const deploy = new Deploy();
		const confirm = jest.fn().mockResolvedValue( true );

		await deploy.checkGitState( fakeGit( {
			'rev-parse': { ok: true, stdout: 'feature' },
			'rev-list': { ok: true, stdout: '0\t1' }
		} ), confirm );

		expect( confirm.mock.calls ).toEqual( [
			[ 'Warning: the current git branch is feature, not master. Continue? y/n ' ],
			[ 'Warning: the current git branch is 1 commit(s) behind its upstream. Continue? y/n ' ]
		] );
	} );

	test( 'checkGitState cancels the deployment when a warning is declined', async () => {
		const deploy = new Deploy();
		deploy.fail = jest.fn( ( message ) => {
			throw new Error( message );
		} );
		const confirm = jest.fn().mockResolvedValue( false );

		await expect( deploy.checkGitState( fakeGit( {
			'rev-parse': { ok: true, stdout: 'feature' },
			'rev-list': { ok: true, stdout: '0\t0' }
		} ), confirm ) ).rejects.toThrow( 'Deployment cancelled.' );
		expect( confirm ).toHaveBeenCalledTimes( 1 );
	} );

	test( 'execute checks git state before prompting for the passphrase', async () => {
		const deploy = new Deploy();
		deploy.checkGitState = jest.fn().mockRejectedValue( new Error( 'Deployment cancelled.' ) );
		deploy.promptHidden = jest.fn();

		await expect( deploy.execute() ).rejects.toThrow( 'Deployment cancelled.' );
		expect( deploy.promptHidden ).not.toHaveBeenCalled();
	} );

	test( 'deploy wipes public_html, uploads both archives, and verifies the upload', async () => {
		const deploy = new Deploy();
		const creds = {
			TOOLFORGE_USERNAME: 'example',
			TOOLFORGE_SSH_KEY_PATH: 'key',
			TOOLFORGE_TOOL_NAME: 'novem-test'
		};
		deploy.remote = jest.fn().mockResolvedValue();
		deploy.tarDist = jest.fn().mockReturnValue( 'dist-stream' );
		deploy.tarLighttpdConfig = jest.fn().mockReturnValue( 'config-stream' );

		await deploy.deploy( creds );

		expect( deploy.remote ).toHaveBeenNthCalledWith( 1, creds, 'cd ~/public_html && find . -mindepth 1 -delete' );
		expect( deploy.remote ).toHaveBeenNthCalledWith( 2, creds, 'cd ~/public_html && tar -xf -', 'dist-stream' );
		expect( deploy.remote ).toHaveBeenNthCalledWith( 3, creds, 'cd ~ && tar -xf -', 'config-stream' );
		expect( deploy.remote ).toHaveBeenNthCalledWith( 4, creds, 'ls -la ~/public_html' );
	} );

	test( 'execute prompts, builds, secures the key, and deploys', async () => {
		const deploy = new Deploy();
		deploy.checkGitState = jest.fn().mockResolvedValue();
		deploy.loadCredentials = jest.fn().mockReturnValue( { TOOLFORGE_TOOL_NAME: 'novem-test' } );
		deploy.run = jest.fn();
		deploy.promptHidden = jest.fn().mockResolvedValue( 'passphrase' );
		deploy.setupPassphrase = jest.fn().mockResolvedValue();
		deploy.secureKeyIfNeeded = jest.fn();
		deploy.deploy = jest.fn().mockResolvedValue();
		const existsSpy = jest.spyOn( fs, 'existsSync' ).mockReturnValue( true );

		await deploy.execute();

		expect( deploy.run ).toHaveBeenCalledWith( 'npm run build', deploy.frontendDir );
		expect( deploy.promptHidden.mock.invocationCallOrder[ 0 ] ).toBeLessThan( deploy.loadCredentials.mock.invocationCallOrder[ 0 ] );
		expect( deploy.setupPassphrase ).toHaveBeenCalledWith( 'passphrase' );
		expect( deploy.secureKeyIfNeeded ).toHaveBeenCalled();
		expect( deploy.deploy ).toHaveBeenCalled();

		existsSpy.mockRestore();
	} );

	test( 'does not create an SSH helper when the build fails', async () => {
		const deploy = new Deploy();
		deploy.checkGitState = jest.fn().mockResolvedValue();
		deploy.promptHidden = jest.fn().mockResolvedValue( 'passphrase' );
		deploy.loadCredentials = jest.fn().mockReturnValue( {} );
		deploy.run = jest.fn().mockImplementation( () => {
			throw new Error( 'build failed' );
		} );
		deploy.makeAskpass = jest.fn();

		await expect( deploy.execute() ).rejects.toThrow( 'build failed' );
		expect( deploy.promptHidden ).toHaveBeenCalledTimes( 1 );
		expect( deploy.makeAskpass ).not.toHaveBeenCalled();
	} );

	test( 'cleans up the SSH helper if securing the key fails', async () => {
		const deploy = new Deploy();
		deploy.checkGitState = jest.fn().mockResolvedValue();
		deploy.promptHidden = jest.fn().mockResolvedValue( 'passphrase' );
		deploy.loadCredentials = jest.fn().mockReturnValue( {} );
		deploy.run = jest.fn();
		const cleanup = jest.fn();
		deploy.makeAskpass = jest.fn().mockReturnValue( { file: 'askpass', cleanup } );
		deploy.secureKeyIfNeeded = jest.fn().mockImplementation( () => {
			throw new Error( 'key setup failed' );
		} );
		const existsSpy = jest.spyOn( fs, 'existsSync' ).mockReturnValue( true );

		try {
			await expect( deploy.execute() ).rejects.toThrow( 'key setup failed' );
			expect( cleanup ).toHaveBeenCalledTimes( 1 );
		} finally {
			existsSpy.mockRestore();
		}
	} );

	test( 'passphrase setup provides an SSH helper that reads the environment', async () => {
		const deploy = new Deploy();
		const passphrase = 'test \'$ & % "!\\';
		deploy.setupPassphrase( passphrase );
		try {
			expect( deploy.sshEnv.SSH_ASKPASS ).toBe( deploy.askpass.file );
			expect( deploy.sshEnv.SSH_ASKPASS_REQUIRE ).toBe( 'force' );
			expect( fs.readFileSync( deploy.askpass.file, 'utf8' ) ).not.toContain( passphrase );
			for ( const value of [ passphrase, '' ] ) {
				const result = jest.requireActual( 'node:child_process' ).spawnSync( `"${ deploy.askpass.file }"`, {
					shell: true,
					env: { ...deploy.sshEnv, REFILL_SSH_PASSPHRASE: value },
					encoding: 'utf8'
				} );
				expect( result.error || result.stderr ).toBeFalsy();
				expect( result.status ).toBe( 0 );
				expect( result.stdout ).toBe( value + '\n' );
			}
		} finally {
			deploy.askpass.cleanup();
		}
		expect( fs.existsSync( deploy.askpass.file ) ).toBe( false );
	} );

	test( 'tar methods pass the expected directories to tar', () => {
		const stdout = new EventEmitter();
		const fakeTar = new EventEmitter();
		fakeTar.stdout = stdout;
		spawn.mockReturnValue( fakeTar );
		const deploy = new Deploy();

		expect( deploy.tarDist() ).toBe( stdout );
		expect( spawn ).toHaveBeenLastCalledWith(
			'tar',
			[ '-C', deploy.distDir, '-cf', '-', '.' ],
			{ stdio: [ 'ignore', 'pipe', 'inherit' ] }
		);

		expect( deploy.tarLighttpdConfig() ).toBe( stdout );
		expect( spawn ).toHaveBeenLastCalledWith(
			'tar',
			[ '-C', deploy.frontendDir, '-cf', '-', '.lighttpd.conf' ],
			{ stdio: [ 'ignore', 'pipe', 'inherit' ] }
		);
	} );
} );
