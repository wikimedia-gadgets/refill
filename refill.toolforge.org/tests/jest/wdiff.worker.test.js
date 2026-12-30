'use strict';

const { WikEdDiff } = require( '../../libs/wdiff' );

test( 'diff generation does not require browser globals', () => {
	const diff = new WikEdDiff();
	expect( diff.diff( 'old', 'new' ) ).toContain( 'new' );
} );
