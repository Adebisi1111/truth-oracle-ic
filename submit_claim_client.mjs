"""
TruthOracle Client Transaction Script

This script demonstrates the client-to-contract workflow:
1. Creates a client with ABI encoding
2. Sends transaction through the client (not direct contract call)
3. Verifies the transaction was processed correctly

This is the same path the frontend uses:
client.writeContract({
  address: CONTRACT,
  functionName: 'submit_claim',
  args: [claimId, text, evidenceUrl, category],
  value: 0,
})

Run with: node submit_claim_client.mjs
"""
import { createClient, chains } from 'genlayer-js';
import { privateKeyToAccount } from 'viem/accounts';

// TruthOracle Canonical Contract on Bradbury
const CONTRACT = '0xCeaB0725451D69c0bba38248DeA547872Cd73ccc';

// Use the agent account (must have GEN for gas)
const AGENT_KEY = '0xf6e536098748e4d4884c30b588136835ff7b6d6ed0e71dc1dc92753d27b94b26';

const agent = privateKeyToAccount(AGENT_KEY);
const client = createClient({ chain: chains.testnetBradbury, account: agent });

async function wait(ms) {
  return new Promise(r => setTimeout(r, ms));
}

async function main() {
  console.log('=== TruthOracle Client Transaction Script ===');
  console.log('Contract:', CONTRACT);
  console.log('Account:', agent.address);

  // Canonical 4-argument submit_claim signature
  const claimId = 'claim-client-script-1';
  const text = 'The Earth orbits the Sun';
  const evidenceUrl = 'https://en.wikipedia.org/api/rest_v1/page/summary/Sun';
  const category = 'Science';

  console.log('\nSubmitting claim through client...');
  console.log('Args:', { claimId, text, evidenceUrl, category });

  // Send transaction through the client (not calling contract directly)
  // This is the same path the frontend uses
  const txHash = await client.writeContract({
    address: CONTRACT,
    functionName: 'submit_claim',
    args: [claimId, text, evidenceUrl, category],
    value: 0n,
  });

  console.log('Tx hash:', txHash);
  await wait(5000);

  // Wait for receipt
  const receipt = await client.waitForTransactionReceipt({
    hash: txHash,
    status: 'ACCEPTED',
  });
  console.log('Receipt status:', receipt.status);

  // Verify claim stored
  const claim = await client.readContract({
    address: CONTRACT,
    functionName: 'get_claim',
    args: [claimId],
    stateStatus: 'accepted',
  });
  console.log('Claim:', claim);
}

main().catch(console.error);
