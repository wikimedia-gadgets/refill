const fs = require( 'node:fs' );
const path = require( 'node:path' );
const { randomUUID } = require( 'node:crypto' );

const browserErrors = [];

function recordError( entry ) {
	if ( entry.type === 'javascript' || entry.level === 'error' ) {
		browserErrors.push( String( entry.text || entry.type ).slice( 0, 2000 ) );
		if ( browserErrors.length > 20 ) {
			browserErrors.shift();
		}
	}
}

exports.config = {
	runner: 'local',
	before() {
		// WebdriverIO subscribes to log.entryAdded in the Chrome BiDi session.
		browser.on( 'log.entryAdded', recordError );
	},
	beforeTest() {
		browserErrors.length = 0;
	},
	async afterTest( test, context, { passed } ) {
		if ( passed ) {
			return;
		}
		// Keep the original test failure even if the browser has disconnected.
		const id = randomUUID();
		console.error( 'Selenium failure', id, test.title, JSON.stringify( browserErrors ) );
		try {
			const overlay = await browser.execute( () => {
				const frame = document.getElementById( 'webpack-dev-server-client-overlay' );
				if ( !frame ) {
					return null;
				}
				return frame.contentDocument?.body?.innerText?.slice( 0, 8000 ) || 'Overlay present, text unavailable';
			} );
			if ( overlay ) {
				console.error( 'Webpack overlay', id, JSON.stringify( overlay ) );
			}
		} catch ( error ) {
			console.warn( 'Could not inspect Webpack overlay', error.message );
		}
		try {
			const directory = path.join( __dirname, 'selenium-failures' );
			fs.mkdirSync( directory, { recursive: true } );
			await browser.saveScreenshot( path.join( directory, id + '.png' ) );
		} catch ( error ) {
			console.warn( 'Could not save Selenium screenshot', error.message );
		}
	},
	specs: [
		'./tests/selenium/specs/**/*.js'
	],
	maxInstances: 1,
	capabilities: [ {
		browserName: 'chrome',
		'goog:chromeOptions': {
			args: [ '--headless=new', '--no-sandbox', '--disable-dev-shm-usage' ]
		}
	} ],
	logLevel: 'info',
	bail: 0,
	baseUrl: 'http://localhost:8087',
	waitforTimeout: 10000,
	connectionRetryTimeout: 120000,
	connectionRetryCount: 3,
	framework: 'mocha',
	reporters: [ 'spec' ],
	mochaOpts: {
		ui: 'bdd',
		timeout: 60000
	}
};
